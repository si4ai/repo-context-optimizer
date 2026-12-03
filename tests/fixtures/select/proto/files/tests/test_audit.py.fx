"""Builds audit_pb2 from protos/ at test time, as a Makefile or conftest would."""
import importlib.util
from pathlib import Path

from grpc_tools import protoc

ROOT = Path(__file__).resolve().parents[1]


def test_event(tmp_path):
    assert protoc.main(["protoc", f"-I{ROOT / 'protos'}", f"--python_out={tmp_path}",
                        "shop/v1/audit.proto"]) == 0
    spec = importlib.util.spec_from_file_location("audit_pb2", tmp_path / "shop" / "v1" / "audit_pb2.py")
    audit_pb2 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(audit_pb2)
    e = audit_pb2.Event(actor="ci", action="deploy")
    assert (e.actor, e.action) == ("ci", "deploy")
