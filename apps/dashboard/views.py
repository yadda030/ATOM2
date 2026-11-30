from django.shortcuts import render, redirect
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from apps.ranges.models import RangeDeployment, DeployedVM, ActivityLog
from apps.proxmox.services import get_nodes, get_node_status, test_connection
from django.contrib.auth import get_user_model

User = get_user_model()


def landing(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    return render(request, 'landing.html')


@login_required
def dashboard(request):
    user = request.user

    deployments = RangeDeployment.objects.filter(
        user=user
    ).prefetch_related('vms').order_by('-created_at')

    activity = ActivityLog.objects.filter(
        user=user
    ).order_by('-created_at')[:10]

    cache_key = f'dashboard_proxmox_{user.id}'
    cached = cache.get(cache_key)

    if cached is not None:
        connection = cached['connection']
        cluster_stats = dict(cached['cluster_stats'])
    else:
        connection = test_connection(user)
        cluster_stats = {
            'nodes': [],
            'total_vms': 0,
            'nodes_online': 0,
            'total_nodes': 0,
        }

        if connection['status'] == 'connected':
            try:
                nodes = get_nodes(user)
                for node in nodes:
                    try:
                        status = get_node_status(user, node['node'])
                        cluster_stats['nodes'].append({
                            'name': node['node'],
                            'status': node.get('status', 'unknown'),
                            'cpu': round(status.get('cpu', 0) * 100, 1),
                            'memory_used': status.get('memory', {}).get('used', 0),
                            'memory_total': status.get('memory', {}).get('total', 1),
                        })
                        if node.get('status') == 'online':
                            cluster_stats['nodes_online'] += 1
                    except Exception:
                        pass

                cluster_stats['total_nodes'] = len(nodes)
            except Exception:
                pass

        cache.set(cache_key, {'connection': connection, 'cluster_stats': cluster_stats}, timeout=30)

    if connection['status'] == 'connected':
        cluster_stats['total_vms'] = DeployedVM.objects.filter(
            deployment__user=user, status='running'
        ).count()

    context = {
        'deployments': deployments,
        'activity': activity,
        'cluster_stats': cluster_stats,
        'connection': connection,
    }

    return render(request, 'dashboard/dashboard.html', context)

@login_required
def connection_status(request):
    from apps.proxmox.services import test_connection
    connection = test_connection(request.user)
    return render(request, 'dashboard/partials/connection_status.html', {
        'connection': connection
    })

def custom_404(request, exception):
    return render(request, '404.html', status=404)