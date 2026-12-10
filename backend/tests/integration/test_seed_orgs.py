from uuid import uuid4

import pytest

from founding.cli import read_seed_orgs
from founding.core.db import get_sessionmaker
from founding.core.identity import OrgIdMismatch, get_or_create_org
from tests.conftest import CONTENT_DIR


async def test_a_seeded_org_keeps_the_id_keycloak_puts_in_tokens(migrated_db: None) -> None:
    org_id, slug = uuid4(), f"seed-{uuid4().hex[:8]}"
    async with get_sessionmaker()() as session:
        created = await get_or_create_org(session, slug, "Seed", org_id)
        again = await get_or_create_org(session, slug, "Seed", org_id)
        assert created.id == again.id == org_id
        with pytest.raises(OrgIdMismatch):
            await get_or_create_org(session, slug, "Seed", uuid4())


def test_the_seed_file_lists_fluxgate_and_a_second_org() -> None:
    slugs = [slug for _id, slug, _name in read_seed_orgs(CONTENT_DIR)]
    assert slugs[0] == "fluxgate" and len(slugs) == 2
