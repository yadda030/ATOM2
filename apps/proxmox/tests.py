from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.test import TestCase
from apps.config_server.models import Script
from apps.ranges.models import (
    RangeDeployment,
    RangeTemplate,
    VMTemplate,
    DeployedVM,
    DeployedVMVariable,
)
from .tasks import _render_script, deploy_range, start_range, stop_range
from .services import get_vm_ip

User = get_user_model()


class ProxmoxTasksTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username='operator',
            password='password123',
            proxmox_host='https://10.0.0.10:8006',
            proxmox_user='root@pam',
            proxmox_token_name='tok',
            proxmox_token_value='secret',
        )
        self.template = RangeTemplate.objects.create(name='Range1', created_by=self.user)
        self.script = Script.objects.create(
            name='Bootstrap',
            script_type='bootstrap',
            script_language='bash',
            content='URL="{{ api_url }}"\nPASS=\'{{ db_pass }}\'',
            created_by=self.user,
        )
        self.vm_template = VMTemplate.objects.create(
            range_template=self.template,
            name='ubuntu',
            proxmox_template_id=101,
            node='pve1',
            config_script=self.script,
        )
        self.deployment = RangeDeployment.objects.create(
            user=self.user,
            range_template=self.template,
            name='dep-test',
        )
        self.vm = DeployedVM.objects.create(
            deployment=self.deployment,
            vm_template=self.vm_template,
            name='ubuntu-1',
            node='pve1',
        )

    def test_render_script_does_not_html_escape(self):
        DeployedVMVariable.objects.create(
            deployed_vm=self.vm,
            key='api_url',
            value='http://10.0.0.5:8080/api?a=1&b=2',
        )
        DeployedVMVariable.objects.create(
            deployed_vm=self.vm,
            key='db_pass',
            value="p@ss'<>\"&123",
        )
        rendered = _render_script(self.vm, self.script)
        self.assertIn('URL="http://10.0.0.5:8080/api?a=1&b=2"', rendered)
        self.assertIn("PASS='p@ss'<>\"&123'", rendered)
        self.assertNotIn('&amp;', rendered)
        self.assertNotIn('&#x27;', rendered)

    @patch('apps.proxmox.tasks._get_next_vmid', side_effect=RuntimeError('Proxmox unreachable'))
    @patch('apps.proxmox.services.validate_range_template', return_value=[])
    def test_deploy_range_marks_error_when_all_vms_fail(self, _mock_val, _mock_vmid):
        result = deploy_range(self.deployment.pk)
        self.deployment.refresh_from_db()
        self.vm.refresh_from_db()
        self.assertEqual(self.vm.status, 'error')
        self.assertEqual(self.deployment.status, 'error')
        self.assertIn('failed', result)

    @patch('apps.proxmox.services.start_vm')
    def test_start_range_task(self, mock_start):
        self.vm.proxmox_vmid = 200
        self.vm.status = 'stopped'
        self.vm.save()
        start_range(self.deployment.pk)
        mock_start.assert_called_once_with(self.user, 'pve1', 200)
        self.vm.refresh_from_db()
        self.deployment.refresh_from_db()
        self.assertEqual(self.vm.status, 'running')
        self.assertEqual(self.deployment.status, 'running')

    @patch('apps.proxmox.services.get_proxmox_connection')
    def test_get_vm_ip_matches_mac(self, mock_conn):
        mock_conn.return_value.nodes.return_value.qemu.return_value.agent.return_value.get.return_value = {
            'result': [
                {
                    'hardware-address': 'aa:bb:cc:dd:ee:01',
                    'ip-addresses': [
                        {'ip-address-type': 'ipv4', 'ip-address': '127.0.0.1'},
                        {'ip-address-type': 'ipv4', 'ip-address': '192.168.10.50'},
                    ],
                }
            ]
        }
        ip = get_vm_ip(self.user, 'pve1', 200, mac_address='AA:BB:CC:DD:EE:01')
        self.assertEqual(ip, '192.168.10.50')
