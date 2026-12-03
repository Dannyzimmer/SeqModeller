from __future__ import annotations

from seqmodeller.domain.molecules import PROTEIN
from seqmodeller.ui.charts import sequence_color
from seqmodeller.ui.results import AlignmentView


def test_all_protein_residues_have_distinct_colors(qapp):
    colors = {
        symbol: sequence_color(symbol, "protein") for symbol in PROTEIN.canonical
    }
    assert len(set(color.name() for color in colors.values())) == len(PROTEIN.canonical)
    assert all(color.name().lower() != "#8e8e93" for color in colors.values())
    assert sequence_color("A", "protein").name() != sequence_color("A", "dna").name()


def test_zoom_buttons_change_column_width(qapp):
    view = AlignmentView()
    view.zoom.setValue(16)
    view.zoom_out_button.click()
    assert view.zoom.value() == 12
    view.zoom_in_button.click()
    assert view.zoom.value() == 16
    view.zoom.setValue(4)
    view.zoom_out_button.click()
    assert view.zoom.value() == 2


def test_motif_field_has_room(qapp):
    view = AlignmentView()
    assert view.find_edit.minimumWidth() >= 240


def test_info_button_uses_half_second_hint(qapp):
    from seqmodeller.ui.widgets import InfoButton

    button = InfoButton("Title", "Description")
    assert button._timer.interval() == 500
    button._show_hint()
    from seqmodeller.ui.widgets import HintPopup

    assert HintPopup._current is not None
    HintPopup.hide_current()
