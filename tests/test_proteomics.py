import pytest

from solvio.chat_figures import FIGURE, question_attachment


def test_protein_selection_reveals_only_single_result_and_validates_qc():
    protein = dict(name="test", mean=18, effect=-1.3, p=0.01, adjusted=0.02, a=2, b=2)
    samples = [dict(group=g, observed=2, quartiles=[15, 16, 17]) for g in "ABBA"]
    fig = dict(
        kind="proteomics",
        qc=samples,
        initial=0,
        total=3,
        tested=2,
        proteins=[protein, dict(protein, name="other")],
    )
    saved = dict(figure=fig, name="analysis.txt", text="Summary", chart={})
    selection = question_attachment(saved, 1)
    assert selection["selection"]["label"] == "other"
    assert "observed A/B 2/2" in selection["selection"]["detail"]
    assert "figure" not in selection and "test" not in str(selection)
    for invalid in [
        dict(initial=2),
        dict(total=1),
        dict(tested=3),
        dict(proteins=[protein] * 2),
        dict(qc=[dict(samples[0], observed=0), *samples[1:]]),
        dict(qc=[dict(samples[0], quartiles=[18, 16, 15]), *samples[1:]]),
        dict(qc=[dict(samples[0], sampleId="private"), *samples[1:]]),
        dict(proteins=[protein, dict(protein, name="other", a=3)]),
    ]:
        with pytest.raises(ValueError):
            FIGURE.validate_python(fig | invalid)
