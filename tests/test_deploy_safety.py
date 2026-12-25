from types import SimpleNamespace

import pytest

from n8n_gitops.commands import deploy


class FakeClient:
    def __init__(self):
        self.mutations = []

    def list_tags(self):
        return [{"id": "existing-id", "name": "existing"},
                {"id": "unrelated-id", "name": "unrelated"}]

    def list_workflows(self):
        return [{"id": "wf-1", "name": "example", "isArchived": False},
                {"id": "wf-other", "name": "unlisted", "isArchived": False}]

    def create_tag(self, name):
        self.mutations.append(("create_tag", name))
        return {"id": "new-id"}

    def delete_tag(self, tag_id):
        self.mutations.append(("delete_tag", tag_id))

    def create_workflow(self, workflow):
        self.mutations.append(("create_workflow", workflow))
        return {"id": "created-id"}

    def delete_workflow(self, workflow_id):
        self.mutations.append(("delete_workflow", workflow_id))

    def update_workflow(self, workflow_id, workflow):
        self.mutations.append(("update_workflow", workflow_id))

    def activate_workflow(self, workflow_id):
        self.mutations.append(("activate_workflow", workflow_id))

    def deactivate_workflow(self, workflow_id):
        self.mutations.append(("deactivate_workflow", workflow_id))

    def update_workflow_tags(self, workflow_id, tag_ids):
        self.mutations.append(("update_workflow_tags", workflow_id, tag_ids))


def setup_deploy(monkeypatch, tmp_path, *, dry_run=False, prune=False):
    client = FakeClient()
    spec = SimpleNamespace(name="example", active=True, tags=["existing", "new"])
    manifest = SimpleNamespace(tags=["existing", "new"], workflows=[spec])
    observed_plan = []
    monkeypatch.setattr(deploy, "load_auth", lambda *_: SimpleNamespace(api_url="http://fake.invalid", api_key="synthetic", insecure=False))
    monkeypatch.setattr(deploy, "create_snapshot", lambda *_: None)
    monkeypatch.setattr(deploy, "load_manifest", lambda *_: manifest)
    monkeypatch.setattr(deploy, "N8nClient", lambda *a, **k: client)
    monkeypatch.setattr(deploy, "_build_deployment_plan", lambda *a: [{"spec": spec, "workflow": {"name": "example", "nodes": [], "connections": {}, "settings": {}}, "action": "update", "workflow_id": "wf-1", "is_archived": False, "reports": []}])
    monkeypatch.setattr(deploy, "_print_deployment_plan", lambda plan, pruned: observed_plan.extend(pruned))
    args = SimpleNamespace(repo_root=str(tmp_path), git_ref=None, dry_run=dry_run, prune=prune)
    return client, args, observed_plan


@pytest.mark.parametrize("prune", [False, True])
def test_dry_run_never_mutates_remote_state(monkeypatch, tmp_path, prune):
    client, args, pruned = setup_deploy(monkeypatch, tmp_path, dry_run=True, prune=prune)
    with pytest.raises(SystemExit) as result:
        deploy.run_deploy(args)
    assert result.value.code == 0
    assert [wf["id"] for wf in pruned] == (["wf-other"] if prune else [])
    assert client.mutations == []


def test_normal_deploy_preserves_tag_mapping_and_pruning(monkeypatch, tmp_path):
    client, args, _ = setup_deploy(monkeypatch, tmp_path)
    deploy.run_deploy(args)
    assert ("create_tag", "new") in client.mutations
    assert ("delete_tag", "unrelated-id") in client.mutations
    assert ("update_workflow", "wf-1") in client.mutations
    assert ("activate_workflow", "wf-1") in client.mutations
    assert ("update_workflow_tags", "wf-1", ["existing-id", "new-id"]) in client.mutations
    assert not any(m[0] == "delete_workflow" for m in client.mutations)
