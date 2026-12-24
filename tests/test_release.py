"""Automatic release and rollback, with Azure simulated."""

import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[1] / "scripts"))
import release  # noqa: E402

OLD, NEW = "ghcr.io/me/sam-bot:old", "ghcr.io/me/sam-bot:new"


class Azure:
    """`broken` images never start, and Azure refuses `missing` ones."""

    def __init__(self, broken=(), missing=()):
        self.image, self.broken, self.missing, self.updates = OLD, broken, missing, []

    def az(self, action, *options):
        assert options[:4] == ("--name", "sam-test", "--resource-group", "sam-test")
        if action == "update":
            self.updates.append(options[-1])
            if options[-1] in self.missing:
                raise RuntimeError("manifest unknown")
            self.image = options[-1]
        ingress = {"fqdn": "sam.example"}
        template = {"containers": [{"image": self.image}]}
        return {"properties": {"template": template, "configuration": {"ingress": ingress}}}

    def health(self, address):
        assert address == "https://sam.example/health"
        return {} if self.image in self.broken else {"version": self.image.rpartition(":")[2]}


@pytest.fixture
def run(monkeypatch):
    def run(**faults):
        azure, clock = Azure(**faults), iter(range(0, 100_000, 5))
        monkeypatch.setattr(release, "az", azure.az)
        monkeypatch.setattr(release, "health", azure.health)
        monkeypatch.setattr(release.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(release.time, "monotonic", lambda: next(clock))
        return release.release("test", NEW), azure

    return run


def test_a_good_version_stays(run):
    worked, azure = run()
    assert worked and azure.updates == [NEW]


@pytest.mark.parametrize("fault", ["broken", "missing"])
def test_a_bad_version_is_replaced_by_the_old_one(run, fault, capsys):
    worked, azure = run(**{fault: (NEW,)})
    assert not worked and azure.updates == [NEW, OLD] and azure.image == OLD
    assert "went back to the old version" in capsys.readouterr().out


def test_it_says_so_if_nothing_works(run, capsys):
    worked, _ = run(broken=(NEW, OLD))
    assert not worked and "THE OLD VERSION FAILED TOO" in capsys.readouterr().out
