from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, Http404, JsonResponse
from django.utils import timezone
from django.forms import formset_factory
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from .models import Script, ScriptVariable, MachineConfig
from .forms import ScriptForm, ScriptVariableForm
from apps.ranges.models import Tag, ActivityLog
import json
import re


def _normalize_line_endings(content, language=None):
    """Normalize line endings based on script language (CRLF for PowerShell, LF otherwise)."""
    normalized = content.replace('\r\n', '\n').replace('\r', '\n')
    if language == 'powershell':
        return normalized.replace('\n', '\r\n')
    return normalized


def serve_script(request, mac_address):
    try:
        config = MachineConfig.objects.select_related(
            'deployed_vm__vm_template__config_script'
        ).get(mac_address__iexact=mac_address)
        config.has_checked_in = True
        config.last_checkin = timezone.now()
        config.save(update_fields=['has_checked_in', 'last_checkin'])

        language = None
        if config.deployed_vm and config.deployed_vm.vm_template and config.deployed_vm.vm_template.config_script:
            language = config.deployed_vm.vm_template.config_script.script_language

        content = _normalize_line_endings(config.config_script, language)
        return HttpResponse(content, content_type='text/plain')
    except MachineConfig.DoesNotExist:
        raise Http404


@csrf_exempt
@require_POST
def report_checkin(request, mac_address):
    """Receive boot script execution status and optional log output from a deployed VM."""
    config = MachineConfig.objects.select_related('deployed_vm__deployment__user').filter(
        mac_address__iexact=mac_address
    ).first()
    if config is None:
        raise Http404

    payload = {}
    if request.content_type and 'application/json' in request.content_type:
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (json.JSONDecodeError, UnicodeDecodeError):
            return JsonResponse({'error': 'Invalid JSON payload'}, status=400)
    else:
        payload = request.POST

    status_val = (payload.get('status') or 'success').strip().lower()
    valid_statuses = dict(MachineConfig.CHECKIN_STATUS_CHOICES)
    if status_val not in valid_statuses:
        return JsonResponse({'error': 'Invalid status'}, status=400)

    log_text = str(payload.get('log') or '')[:16384]

    config.has_checked_in = True
    config.last_checkin = timezone.now()
    config.checkin_status = status_val
    config.checkin_log = log_text
    config.save(update_fields=['has_checked_in', 'last_checkin', 'checkin_status', 'checkin_log'])

    vm = config.deployed_vm
    if vm and vm.deployment and vm.deployment.user:
        event_type = 'vm_failed' if status_val == 'failed' else 'vm_checkin'
        ActivityLog.objects.create(
            user=vm.deployment.user,
            event_type=event_type,
            message=f"VM '{vm.name}' reported boot status: {status_val}.",
        )

    return JsonResponse({'status': status_val, 'mac_address': config.mac_address})


@login_required
def script_list(request):
    script_type = request.GET.get('type', '')
    search = request.GET.get('search', '')

    scripts = Script.objects.filter(
        created_by=request.user
    ) | Script.objects.filter(
        visibility__in=('public_view', 'public_edit')
    )

    scripts = scripts.distinct()

    if script_type:
        scripts = scripts.filter(script_type=script_type)
    if search:
        scripts = scripts.filter(name__icontains=search)

    scripts = scripts.prefetch_related('tags', 'variables').order_by('-created_at')

    for script in scripts:
        script.can_edit = script.is_editable_by(request.user)

    context = {
        'scripts': scripts,
        'script_type': script_type,
        'search': search,
    }
    return render(request, 'config_server/script_list.html', context)


@login_required
def script_edit(request, pk=None):
    if pk:
        script = get_object_or_404(Script, pk=pk)
        if not script.is_visible_to(request.user):
            messages.error(request, 'You do not have permission to view this script.')
            return redirect('script_list')
        can_edit = script.is_editable_by(request.user)
    else:
        script = None
        can_edit = True

    ScriptVariableFormSet = formset_factory(ScriptVariableForm, extra=0, can_delete=True)

    if request.method == 'POST':
        if not can_edit:
            messages.error(request, 'You do not have permission to edit this script.')
            return redirect('script_list')

        form = ScriptForm(request.POST, instance=script)
        formset = ScriptVariableFormSet(request.POST, prefix='variables')

        if form.is_valid() and formset.is_valid():
            instance = form.save(commit=False)
            if not pk:
                instance.created_by = request.user
            instance.save()

            # Handle tags manually
            tag_names = [t.strip() for t in request.POST.get('tags', '').split(',') if t.strip()]
            tags = []
            for name in tag_names:
                tag, _ = Tag.objects.get_or_create(name=name)
                tags.append(tag)
            instance.tags.set(tags)

            # Save variables
            ScriptVariable.objects.filter(script=instance, is_system=False).delete()
            for var_form in formset:
                if var_form.cleaned_data and not var_form.cleaned_data.get('DELETE'):
                    var = var_form.save(commit=False)
                    var.script = instance
                    var.is_system = False
                    var.save()

            messages.success(request, 'Script saved successfully.')
            return redirect('script_list')
    else:
        form = ScriptForm(instance=script)
        initial = []
        if script:
            initial = list(script.variables.filter(is_system=False).values(
                'key', 'variable_type', 'default_value', 'description', 'required'
            ))
        formset = ScriptVariableFormSet(prefix='variables', initial=initial)

    # Build existing tags for display
    existing_tags = ''
    existing_tags_list = []
    if script:
        existing_tags_list = list(script.tags.values_list('name', flat=True))
        existing_tags = ','.join(existing_tags_list)

    system_vars = []
    if script:
        system_vars = script.variables.filter(is_system=True)

    context = {
        'form': form,
        'formset': formset,
        'script': script,
        'system_vars': system_vars,
        'can_edit': can_edit,
        'existing_tags': existing_tags,
        'existing_tags_list': existing_tags_list,
    }
    return render(request, 'config_server/script_edit.html', context)


@login_required
def script_delete(request, pk):
    script = get_object_or_404(Script, pk=pk)
    if not script.is_editable_by(request.user):
        messages.error(request, 'You do not have permission to delete this script.')
        return redirect('script_list')
    if request.method == 'POST':
        script.delete()
        messages.success(request, 'Script deleted.')
    return redirect('script_list')

def serve_script_raw(request, identifier):
    public_vis = ('public_view', 'public_edit')
    try:
        pk = int(identifier)
        script = get_object_or_404(Script, pk=pk, visibility__in=public_vis)
    except ValueError:
        script = (
            Script.objects.filter(name=identifier, visibility__in=public_vis)
            .order_by('-updated_at')
            .first()
        )
        if script is None:
            raise Http404

    content = _normalize_line_endings(script.content, script.script_language)
    return HttpResponse(content, content_type='text/plain')

@login_required
def script_export(request, pk):
    script = get_object_or_404(Script, pk=pk)

    if not script.is_visible_to(request.user):
        messages.error(request, 'You do not have permission to export this script.')
        return redirect('script_list')

    payload = {
        'atom2_export': True,
        'version': 1,
        'name': script.name,
        'description': script.description or '',
        'script_type': script.script_type,
        'script_language': script.script_language,
        'visibility': script.visibility,
        'tags': list(script.tags.values_list('name', flat=True)),
        'variables': [
            {
                'key': v.key,
                'variable_type': v.variable_type,
                'default_value': v.default_value or '',
                'description': v.description or '',
                'required': v.required,
            }
            for v in script.variables.filter(is_system=False)
        ],
        'content': script.content,
    }

    safe_name = re.sub(r'[^a-z0-9_-]+', '_', script.name.lower()).strip('_') or 'script'
    filename = f'{safe_name}.json'
    response = HttpResponse(
        json.dumps(payload, indent=2),
        content_type='application/json',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


@login_required
def script_import(request):
    if request.method != 'POST':
        return redirect('script_list')

    uploaded_file = request.FILES.get('import_file')
    if not uploaded_file:
        messages.error(request, 'No file uploaded.')
        return redirect('script_list')

    try:
        payload = json.loads(uploaded_file.read().decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        messages.error(request, 'Invalid file — could not parse JSON.')
        return redirect('script_list')

    if not payload.get('atom2_export'):
        messages.error(request, 'Invalid file — not an Atom2 script export.')
        return redirect('script_list')

    # Resolve name collision
    name = payload.get('name', 'Imported Script')
    if Script.objects.filter(name=name).exists():
        name = f"{name} (imported)"
        # Keep incrementing if still colliding
        counter = 2
        base_name = name
        while Script.objects.filter(name=name).exists():
            name = f"{base_name} {counter}"
            counter += 1

    valid_languages = dict(Script.SCRIPT_LANGUAGES)
    script_language = payload.get('script_language', 'bash')
    if script_language not in valid_languages:
        script_language = 'bash'

    # Create script — always private on import
    script = Script.objects.create(
        name=name,
        description=payload.get('description', ''),
        script_type=payload.get('script_type', 'config'),
        script_language=script_language,
        content=payload.get('content', ''),
        created_by=request.user,
        visibility='private',
    )

    # Tags
    for tag_name in payload.get('tags', []):
        tag_name = tag_name.strip()
        if tag_name:
            tag, _ = Tag.objects.get_or_create(name=tag_name)
            script.tags.add(tag)

    # Variables
    for var in payload.get('variables', []):
        ScriptVariable.objects.create(
            script=script,
            key=var.get('key', ''),
            variable_type=var.get('variable_type', 'string'),
            default_value=var.get('default_value', '') or None,
            description=var.get('description', '') or None,
            required=var.get('required', True),
            is_system=False,
        )

    messages.success(request, f'Script "{name}" imported successfully.')
    return redirect('script_list')