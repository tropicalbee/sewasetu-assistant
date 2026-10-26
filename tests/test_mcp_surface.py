"""What an MCP client sees: schemas, annotations, error flags, lookups, instructions."""
import threading
from datetime import datetime
from types import SimpleNamespace

import pytest
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError as SDKToolError
from mcp.types import CallToolResult

from sevasetu import portal
from sevasetu.auth import oauth
from sevasetu.mcp import citizen, common, officer

MOBILE, OTHER = "9800000021", "9800000022"


@pytest.fixture
def as_citizen(monkeypatch, portal_db):
    principal = SimpleNamespace(subject="citizen:" + MOBILE, role="citizen", identity=MOBILE)
    monkeypatch.setattr(citizen, "current_principal", lambda role: principal)
    monkeypatch.setattr(portal, "now_ist", lambda: datetime(2026, 10, 13, 12))
    return principal


@pytest.fixture
def as_officer(monkeypatch, portal_db):
    principal = SimpleNamespace(subject="officer:" + portal.ADMIN_USERNAME, role="officer",
                                identity=portal.ADMIN_USERNAME)
    monkeypatch.setattr(common, "current_principal", lambda role: principal)
    return principal


def _data(**changes):
    return {"applicant_name": "Synthetic Applicant", "dob": "01/01/1950", "village": "Synthetic village",
            "block": "Sonari", "bank_account": "123456789012", **changes}


async def _tools(register):
    server = FastMCP("surface test")
    register(server)
    return server, {tool.name: tool for tool in await server.list_tools()}


async def test_citizen_tools_declare_titles_and_effect_annotations(portal_db):
    _, tools = await _tools(citizen.register_tools)
    assert all(tool.title and tool.annotations for tool in tools.values())
    assert tools["citizen_application_status"].annotations.readOnlyHint is True
    assert tools["citizen_submit_application"].annotations.readOnlyHint is False
    assert tools["citizen_withdraw_application"].annotations.destructiveHint is True
    assert all(tool.annotations.openWorldHint is False for tool in tools.values())


async def test_officer_decision_is_marked_destructive(portal_db):
    _, tools = await _tools(officer.register_tools)
    assert tools["officer_decide_application"].annotations.destructiveHint is True
    assert tools["officer_list_applications"].annotations.readOnlyHint is True


async def test_application_data_schema_names_and_describes_every_field(portal_db):
    _, tools = await _tools(citizen.register_tools)
    schema = tools["citizen_submit_application"].inputSchema
    definition = schema["$defs"]["ApplicationData"]
    assert set(definition["properties"]) == set(citizen.FIELD_LIMITS)
    assert definition["additionalProperties"] is False
    assert all(field.get("description") for field in definition["properties"].values())
    assert "DD/MM/YYYY" in definition["properties"]["dob"]["description"]


async def test_sdk_rejects_unknown_application_fields(as_citizen, proof_for):
    server, _ = await _tools(citizen.register_tools)
    with pytest.raises(SDKToolError):
        await server.call_tool("citizen_submit_application", {
            "data": _data(mobile=OTHER), "document_id": proof_for(MOBILE), "declaration_confirmed": True})
    assert portal_db_count(as_citizen) == 0


def portal_db_count(_):
    with common.transaction() as (_, cur):
        cur.execute("SELECT count(*) FROM applications")
        return cur.fetchone()[0]


async def test_portal_failures_are_flagged_as_mcp_errors(as_citizen):
    server, _ = await _tools(citizen.register_tools)
    result = await server.call_tool("citizen_withdraw_application", {"application_id": 1, "confirmed": False})
    assert isinstance(result, CallToolResult) and result.isError is True
    assert result.structuredContent["error"]["code"] == "confirmation_required"


async def test_successful_tools_are_not_flagged(as_citizen):
    server, _ = await _tools(citizen.register_tools)
    result = await server.call_tool("citizen_scheme_info", {})
    assert not isinstance(result, CallToolResult)
    _, structured = result
    assert structured["ok"] is True
    assert structured["field_choices"]["gender"] == ["Male", "Female", "Other"]


async def test_tools_publish_structured_output_schemas(portal_db):
    for register in (citizen.register_tools, officer.register_tools):
        _, tools = await _tools(register)
        assert all(tool.outputSchema for tool in tools.values())


async def test_tools_run_off_the_event_loop_thread(portal_db):
    loop_thread = threading.get_ident()
    seen = []

    @common.safe_tool
    def probe() -> dict:
        seen.append(threading.get_ident())
        return {"ok": True}

    assert await common.sdk_tool(probe)() == {"ok": True}
    assert seen and seen[0] != loop_thread


def test_citizen_status_by_application_number(as_citizen, proof_for):
    submitted = citizen.citizen_submit_application(_data(), proof_for(MOBILE), True)
    assert submitted["status_url"] == oauth.ISSUER + "/application/%d" % submitted["application_id"]
    by_number = citizen.citizen_application_status(application_no=submitted["application_no"].lower())
    assert by_number["ok"] and by_number["application"]["application_id"] == submitted["application_id"]
    assert by_number["assistant_can_withdraw"] is True
    as_citizen.identity = OTHER
    assert citizen.citizen_application_status(application_no=submitted["application_no"])["error"]["code"] == "not_found"


@pytest.mark.parametrize("arguments", [{}, {"application_id": 1, "application_no": "SSP26000001"},
                                       {"application_no": "SSP-26"}, {"application_no": "x" * 21}])
def test_status_lookup_needs_exactly_one_valid_key(as_citizen, arguments):
    assert citizen.citizen_application_status(**arguments)["error"]["code"] == "invalid_input"


def _insert(number, block="Sonari"):
    with common.transaction() as (_, cur):
        cur.execute("INSERT INTO applications (application_no, applicant_name, mobile, block, status, submitted_at) "
                    "VALUES (%s,%s,%s,%s,'PENDING',%s) RETURNING id",
                    (number, "Synthetic", "9700000001", block, portal.now_ist()))
        return cur.fetchone()[0]


def test_officer_lookup_by_number_and_ambiguity(as_officer, monkeypatch):
    monkeypatch.setattr(common, "enabled_blocks", lambda: ("Sonari", "Rajapara"))
    single = _insert("SSP26000011")
    assert officer.officer_get_application(application_no="ssp26000011")["application"]["application_id"] == single
    # Duplicates exist only in a database that has not yet applied migration 006.
    with common.transaction() as (_, cur):
        cur.execute("DROP INDEX uq_app_application_no")
    first, second = _insert("SSP26000012"), _insert("SSP26000012")
    ambiguous = officer.officer_get_application(application_no="SSP26000012")
    assert ambiguous["error"]["code"] == "ambiguous"
    assert str(first) in ambiguous["error"]["message"] and str(second) in ambiguous["error"]["message"]
    _insert("SSP26000013", block="Namti")
    assert officer.officer_get_application(application_no="SSP26000013")["error"]["code"] == "not_found"
    assert officer.officer_get_application()["error"]["code"] == "invalid_input"


def test_servers_publish_role_specific_instructions(portal_db):
    from sevasetu.asgi import make_server
    citizen_server = make_server("citizen", citizen.register_tools, citizen.INSTRUCTIONS)
    officer_server = make_server("officer", officer.register_tools, officer.INSTRUCTIONS)
    assert "declaration_confirmed=true" in citizen_server.instructions
    assert "Never ask for the document, OTPs or passwords" in citizen_server.instructions
    assert "confirmed=true" in officer_server.instructions and "officer_" not in citizen_server.instructions
