import asyncio
from datetime import datetime, timezone

import pytest

from vigie.debit import Limiteur, attente, lire_retry_after


class FausseHorloge:
    """Le temps n'avance que lorsqu'on dort : tests rapides et exacts."""

    def __init__(self):
        self.t = 100.0

    def lire(self):
        return self.t

    async def dormir(self, secondes):
        self.t += secondes


def test_delai_entre_deux_requetes():
    async def scenario():
        h = FausseHorloge()
        limiteur = Limiteur(2, delai=1.0, horloge=h.lire, dormir=h.dormir)
        departs = []
        for _ in range(3):
            async with limiteur.place():
                departs.append(h.t)
        assert departs == [100.0, 101.0, 102.0]
    asyncio.run(scenario())


def test_suspension_retarde_toutes_les_requetes():
    async def scenario():
        h = FausseHorloge()
        limiteur = Limiteur(3, horloge=h.lire, dormir=h.dormir)
        limiteur.suspendre(7)
        limiteur.suspendre(2)  # ne raccourcit pas une suspension en cours
        async with limiteur.place():
            assert h.t == 107.0
    asyncio.run(scenario())


def test_simultaneite_bornee():
    async def scenario():
        limiteur, en_cours, maximum = Limiteur(3), 0, 0

        async def requete():
            nonlocal en_cours, maximum
            async with limiteur.place():
                en_cours += 1
                maximum = max(maximum, en_cours)
                await asyncio.sleep(0.01)
                en_cours -= 1

        await asyncio.gather(*(requete() for _ in range(12)))
        assert maximum == 3
    asyncio.run(scenario())


@pytest.mark.parametrize("valeur, attendu", [
    ("3", 3.0), ("0", 0.0), (None, None), ("bientôt", None),
    ("Mon, 30 Nov 2026 10:00:30 GMT", 30.0),
    ("Mon, 30 Nov 2026 09:00:00 GMT", 0.0),
])
def test_lecture_retry_after(valeur, attendu):
    maintenant = datetime(2026, 11, 30, 10, 0, 0, tzinfo=timezone.utc)
    assert lire_retry_after(valeur, maintenant) == attendu


def test_attente_sans_retry_after():
    assert [int(attente(None, n)) // 5 for n in range(3)] == [1, 2, 4]
    assert all(attente(None, 0) >= 5 for _ in range(200))
    assert attente("2", 4) == 2.0
