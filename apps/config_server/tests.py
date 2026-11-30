import io
import json
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from apps.ranges.models import RangeDeployment, RangeTemplate, VMTemplate, DeployedVM
from .models import Script, MachineConfig

User = get_user_model()


class ConfigServerViewsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='admin', password='password123')
        self.template = RangeTemplate.objects.create(name='Lab', created_by=self.user)
        self.ps_script = Script.objects.create(
            name='PS Setup',
            script_type='config',
            script_language='powershell',
            content='echo "line1"\necho "line2"',
            created_by=self.user,
            visibility='public_view',
        )
        self.vm_template = VMTemplate.objects.create(
            range_template=self.template,
            name='win10',
            proxmox_template_id=100,
            node='pve1',
            config_script=self.ps_script,
        )
        self.deployment = RangeDeployment.objects.create(
            user=self.user,
            range_template=self.template,
            name='dep1',
        )
        self.vm = DeployedVM.objects.create(
            deployment=self.deployment,
            vm_template=self.vm_template,
            name='win10-1',
            mac_address='AA:BB:CC:DD:EE:FF',
            node='pve1',
        )
        self.config = MachineConfig.objects.create(
            deployed_vm=self.vm,
            mac_address='AA:BB:CC:DD:EE:FF',
            config_script='echo "a"\necho "b"',
        )

    def test_serve_script_case_insensitive_mac_and_crlf(self):
        url = reverse('serve_script', kwargs={'mac_address': 'aa:bb:cc:dd:ee:ff'})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.content.decode(), 'echo "a"\r\necho "b"')
        self.config.refresh_from_db()
        self.assertTrue(self.config.has_checked_in)

    def test_serve_script_raw_duplicate_public_names(self):
        Script.objects.create(
            name='PS Setup',
            script_type='config',
            script_language='bash',
            content='echo "newer"',
            created_by=self.user,
            visibility='public_view',
        )
        url = reverse('serve_script_raw', kwargs={'identifier': 'PS Setup'})
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.content.decode(), 'echo "newer"')

    def test_script_export_import_preserves_language(self):
        self.client.force_login(self.user)
        export_resp = self.client.get(reverse('script_export', kwargs={'pk': self.ps_script.pk}))
        self.assertEqual(export_resp.status_code, 200)
        payload = json.loads(export_resp.content.decode())
        self.assertEqual(payload['script_language'], 'powershell')

        uploaded = SimpleUploadedFile(
            'ps_setup.json',
            export_resp.content,
            content_type='application/json',
        )
        import_resp = self.client.post(reverse('script_import'), {'import_file': uploaded})
        self.assertEqual(import_resp.status_code, 302)
        imported = Script.objects.get(name='PS Setup (imported)')
        self.assertEqual(imported.script_language, 'powershell')

    def test_report_checkin_updates_status_and_log(self):
        url = reverse('report_checkin', kwargs={'mac_address': 'aa:bb:cc:dd:ee:ff'})
        resp = self.client.post(
            url,
            data=json.dumps({'status': 'failed', 'log': 'apt-get failed'}),
            content_type='application/json',
        )
        self.assertEqual(resp.status_code, 200)
        self.config.refresh_from_db()
        self.assertTrue(self.config.has_checked_in)
        self.assertEqual(self.config.checkin_status, 'failed')
        self.assertEqual(self.config.checkin_log, 'apt-get failed')
