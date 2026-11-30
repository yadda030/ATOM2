import json
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from .models import (
    RangeDeployment,
    RangeTemplate,
    RangeTemplateNetwork,
    VMTemplate,
    VMTemplateNetwork,
    DeployedVM,
)

User = get_user_model()


class RangeViewsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='rangeuser', password='password123')
        self.template = RangeTemplate.objects.create(name='NetLab', created_by=self.user)
        self.vm_template = VMTemplate.objects.create(
            range_template=self.template,
            name='box1',
            proxmox_template_id=100,
            node='pve1',
        )
        self.deployment = RangeDeployment.objects.create(
            user=self.user,
            range_template=self.template,
            name='active-range',
            status='running',
        )
        self.vm = DeployedVM.objects.create(
            deployment=self.deployment,
            vm_template=self.vm_template,
            name='box1-1',
            proxmox_vmid=205,
            status='running',
            node='pve1',
        )

    def test_range_delete_blocked_when_proxmox_vms_exist(self):
        self.client.force_login(self.user)
        resp = self.client.post(reverse('range_delete', kwargs={'pk': self.deployment.pk}))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(RangeDeployment.objects.filter(pk=self.deployment.pk).exists())

    def test_template_export_import_roundtrip(self):
        net = RangeTemplateNetwork.objects.create(
            range_template=self.template,
            name='WAN',
            proxmox_sdn_zone='zone1',
            proxmox_sdn_vnet='vnet1',
            subnet='10.0.0.0/24',
            gateway='10.0.0.1',
        )
        self.vm_template.vm_role = 'gray_matter'
        self.vm_template.save()
        VMTemplateNetwork.objects.create(
            vm_template=self.vm_template,
            network=net,
            interface_index=1,
            firewall=False,
        )

        self.client.force_login(self.user)
        export_resp = self.client.get(reverse('template_export', kwargs={'pk': self.template.pk}))
        self.assertEqual(export_resp.status_code, 200)
        payload = json.loads(export_resp.content.decode())
        self.assertTrue(payload['atom2_template_export'])

        uploaded = SimpleUploadedFile('netlab.json', export_resp.content, content_type='application/json')
        import_resp = self.client.post(reverse('template_import'), {'import_file': uploaded})
        self.assertEqual(import_resp.status_code, 302)

        imported = RangeTemplate.objects.get(name='NetLab (imported)')
        imported_vm = imported.vm_templates.first()
        self.assertEqual(imported_vm.vm_role, 'gray_matter')
        self.assertFalse(imported_vm.network_interfaces.first().firewall)
