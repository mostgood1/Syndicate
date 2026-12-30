"""The women's live-box writer must read ALL of Division I (groups=50), like the men's: ESPN's default women's list is about 5 games, not about 60."""
import re
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "scripts" / "write_live_box_ncaab.py").read_text(encoding="utf-8")


def test_women_swap_only_changes_the_league_name_and_keeps_groups_50():
    sb = re.search(r'^SB = "([^"]+)"', SRC, re.M).group(1)
    assert "groups=50" in sb and "limit=400" in sb
    women_block = SRC[SRC.index("if a.women:"):SRC.index("BONUS_FOULS, DOUBLE_BONUS_FOULS = 5, 99")]
    assert "womens-college-basketball" in women_block
    assert "limit=400" not in women_block and "groups" not in women_block      # no replace that drops the groups filter
