from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from .models import RangeDeployment, RangeTemplate, VMTemplate, DeployedVM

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
