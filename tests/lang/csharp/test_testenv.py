"""rco.lang.csharp.testenv: NuGet projects and the restored set (card 1422)."""
from __future__ import annotations

from pathlib import Path

from rco.lang.csharp import testenv as cs

LISTED = b'{"version": 1, "projects": [{"path": "<top>/A.csproj", "frameworks": [{"framework": "net8.0"}]}]}'


def runner(outs: dict[str, bytes | None]):
    calls: list[str] = []

    def run(argv):
        calls.append(" ".join(argv))
        return outs.get(" ".join(argv), b"")
    return run, calls


def test_projects_are_the_project_file_directories():
    paths = ["App.sln", "src/App/App.csproj", "tests/App.Tests/App.Tests.fsproj", "Root.csproj",
             "tests/fixtures/sample/Sample.csproj"]
    assert cs.projects(paths) == {"", "src/App", "tests/App.Tests"}


def test_one_root_solution_is_restored_and_listed_whole():
    run, calls = runner({"dotnet list App.sln package --include-transitive --format json": LISTED})
    assert cs.resolved(Path("."), run, ["App.sln", "src/A/A.csproj", "tests/B/B.csproj"]) is not None
    assert calls == ["dotnet restore App.sln", "dotnet list App.sln package --include-transitive --format json"]


def test_without_one_root_solution_each_project_is():
    outs = {f"dotnet list {p} package --include-transitive --format json": LISTED for p in ("a/A.csproj", "b/B.csproj")}
    run, calls = runner(outs)
    assert cs.resolved(Path("."), run, ["a/A.csproj", "b/B.csproj"]) is not None
    assert [c for c in calls if c.startswith("dotnet restore")] == ["dotnet restore a/A.csproj",
                                                                    "dotnet restore b/B.csproj"]


def test_a_failed_restore_or_unreadable_list_is_not_detected():
    run, _ = runner({"dotnet restore A.csproj": None})
    assert cs.resolved(Path("."), run, ["A.csproj"]) is None
    run, _ = runner({"dotnet list A.csproj package --include-transitive --format json": b"Unknown option"})
    assert cs.resolved(Path("."), run, ["A.csproj"]) is None
    run, _ = runner({})
    assert cs.resolved(Path("."), run, ["src/A.cs"]) is None  # no project file


def test_probe_reads_the_install_dotnet_root_names(monkeypatch, tmp_path):
    monkeypatch.delenv("DOTNET_ROOT", raising=False)
    assert cs.probe(Path("."), lambda argv: None) == b"DOTNET_ROOT unset"  # PATH's dotnet is the cmd: components'
    monkeypatch.setenv("DOTNET_ROOT", str(tmp_path / "dotnet"))
    exe = str(tmp_path / "dotnet" / "dotnet")
    outs = {f"{exe} --version": b"8.0.100", f"{exe} --list-sdks": b"8.0.100 [x]"}
    run = lambda argv: outs.get(" ".join(argv))  # noqa: E731
    base = cs.probe(Path("."), run)
    for key in outs:
        assert cs.probe(Path("."), lambda argv, k=key: b"9.0" if " ".join(argv) == k else outs[" ".join(argv)]) != base
    assert cs.probe(Path("."), lambda argv: None) is None  # a DOTNET_ROOT rco cannot run: not detected
