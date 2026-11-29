from __future__ import annotations

import plistlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW_ROOT = ROOT / "src"


def test_workflow_is_wired_for_each_capture_mode() -> None:
    with (WORKFLOW_ROOT / "info.plist").open("rb") as handle:
        workflow = plistlib.load(handle)

    objects = {obj["uid"]: obj for obj in workflow["objects"]}
    keywords = [
        obj for obj in workflow["objects"] if obj["type"] == "alfred.workflow.input.keyword"
    ]

    assert {obj["config"]["keyword"] for obj in keywords} == {"todo", "note", "insp"}

    for keyword in keywords:
        destinations = workflow["connections"][keyword["uid"]]
        assert len(destinations) == 1

        script = objects[destinations[0]["destinationuid"]]
        assert script["type"] == "alfred.workflow.action.script"
        assert script["config"]["type"] == 8
        assert (WORKFLOW_ROOT / script["config"]["scriptfile"]).is_file()

        notifications = workflow["connections"][script["uid"]]
        assert len(notifications) == 1
        notification = objects[notifications[0]["destinationuid"]]
        assert notification["type"] == "alfred.workflow.output.notification"


def test_dynamic_capture_script_filter_is_wired() -> None:
    with (WORKFLOW_ROOT / "info.plist").open("rb") as handle:
        workflow = plistlib.load(handle)

    objects = {obj["uid"]: obj for obj in workflow["objects"]}
    script_filter = next(
        obj
        for obj in workflow["objects"]
        if obj["type"] == "alfred.workflow.input.scriptfilter" and obj["config"]["keyword"] == "oc"
    )

    assert script_filter["config"]["keyword"] == "oc"
    assert script_filter["config"]["scriptfile"] == "./scripts/filter-templates.sh"
    assert script_filter["config"]["alfredfiltersresults"] is False
    assert script_filter["config"]["withspace"] is True

    destinations = workflow["connections"][script_filter["uid"]]
    action = objects[destinations[0]["destinationuid"]]
    assert action["config"]["scriptfile"] == "./scripts/emacs-capture.sh"

    notifications = workflow["connections"][action["uid"]]
    notification = objects[notifications[0]["destinationuid"]]
    assert notification["type"] == "alfred.workflow.output.notification"

    assert (WORKFLOW_ROOT / "emacs" / "org_capture_alfred.el").is_file()


def test_user_configuration_variables_are_unique() -> None:
    with (WORKFLOW_ROOT / "info.plist").open("rb") as handle:
        workflow = plistlib.load(handle)

    variables = [item["variable"] for item in workflow["userconfigurationconfig"]]
    assert len(variables) == len(set(variables))
    assert {"python_version", "emacsclient_path", "org_capture_cache_seconds"} <= set(variables)


def test_dynamic_agenda_script_filter_is_wired() -> None:
    with (WORKFLOW_ROOT / "info.plist").open("rb") as handle:
        workflow = plistlib.load(handle)

    objects = {obj["uid"]: obj for obj in workflow["objects"]}
    agenda = next(
        obj
        for obj in workflow["objects"]
        if obj["type"] == "alfred.workflow.input.scriptfilter" and obj["config"]["keyword"] == "oa"
    )
    assert agenda["config"]["scriptfile"] == "./scripts/filter-agenda.sh"
    assert agenda["config"]["alfredfiltersresults"] is False
    assert agenda["config"]["withspace"] is True
    action = objects[workflow["connections"][agenda["uid"]][0]["destinationuid"]]
    assert action["config"]["scriptfile"] == "./scripts/emacs-agenda.sh"
    notification = objects[workflow["connections"][action["uid"]][0]["destinationuid"]]
    assert notification["type"] == "alfred.workflow.output.notification"
    assert notification["config"]["title"] == "Org agenda"
    for obj in (agenda, action):
        assert (WORKFLOW_ROOT / obj["config"]["scriptfile"]).is_file()
    assert (WORKFLOW_ROOT / "emacs" / "org_agenda_alfred.el").is_file()
    assert "org_agenda_cache_seconds" in {
        entry["variable"] for entry in workflow["userconfigurationconfig"]
    }
