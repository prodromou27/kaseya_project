import json

from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import User
from apps.audit.models import AuditEvent
from apps.customers.models import Customer
from apps.integrations.models import IntegrationInstance
from apps.inventory.models import Asset, GroupMoveBatch, GroupMoveBatchItem, GroupMoveRequest, GroupNode
from apps.inventory.queries import current_observations

assert not IntegrationInstance.objects.filter(is_fixture=False).exists()
assert GroupMoveBatch.objects.count() == GroupMoveBatchItem.objects.count() == 0
customer = Customer.objects.get(code="DEMO-A")
user = User.objects.get(email="demo.superadmin@demo.invalid")
obs = current_observations(customer.id).exclude(group_external_id="").first()
assert obs is not None
node = GroupNode.objects.filter(
    customer=customer, generation=obs.generation, organization_external_id=obs.organization_external_id, is_active=True
).exclude(external_id=obs.group_external_id).first()
assert node is not None
proposal = GroupMoveRequest.objects.create(
    customer=customer, asset=obs.asset, generation=obs.generation, target_group=node,
    source_group_id=obs.group_external_id, source_group_name=obs.group_name, device_name=obs.hostname,
    reason="Fixture preservation proof", policy_impact="Fixture", requested_by=user, expires_at=timezone.now(),
)
models = [Customer, User, Asset, GroupMoveRequest, AuditEvent]
before = {model.__name__: model.objects.count() for model in models}
call_command("migrate", "inventory", "0021", interactive=False, verbosity=0)
assert {model.__name__: model.objects.count() for model in models} == before
assert GroupMoveRequest.objects.get(pk=proposal.pk).reason == "Fixture preservation proof"
call_command("migrate", "inventory", "0022", interactive=False, verbosity=0)
assert {model.__name__: model.objects.count() for model in models} == before
assert GroupMoveBatch.objects.count() == 0
print(json.dumps({"fixture_only": True, "path": "0022 -> 0021 -> 0022", "preserved": before}))
