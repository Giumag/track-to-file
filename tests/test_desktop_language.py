"""Verify the unified desktop template is rendered in one selected language."""
from pathlib import Path
from jinja2 import Environment, FileSystemLoader, select_autoescape

root = Path(__file__).resolve().parents[1]
env = Environment(loader=FileSystemLoader(root / "templates"), autoescape=select_autoescape())
env.globals["url_for"] = lambda endpoint, filename, **kwargs: "/static/" + filename
template = env.get_template("index.html")
for official in (False, True):
    for lang in ("it", "en"):
        html = template.render(preview_catalog=True, preview_fixture=False,
                               spotdl_official=official,
                               spotdl_configuration_available=False,
                               ui_language=lang)
        assert f'<html lang="{lang}">' in html
        expected, forbidden = (("Esporta la tua musica", "Export your music") if lang == "it"
                               else ("Export your music", "Esporta la tua musica"))
        assert expected in html and forbidden not in html
        assert ("Converti file locali" if lang == "it" else "Convert local files") in html
        assert ("Scarica MP3" if lang == "it" else "Download MP3") in html or not official
        for layout in ("content", "flat", "album", "artist", "artist_album", "content_artist_album"):
            assert f'name="outputLayout" value="{layout}"' in html
        assert "Anteprima / Preview" not in html
        assert "Formato / Format" not in html
        assert 'id="spotifyConfig"' not in html
        assert ('id="spotdlUnavailable"' in html) == (not official)
        assert ('data-download-enabled="true"' in html) == official
        if not official:
            dev = template.render(preview_catalog=True, preview_fixture=False,
                                  spotdl_official=False, spotdl_configuration_available=True,
                                  ui_language=lang)
            assert 'id="spotifyConfig"' in dev
print("PASS: Italian and English desktop templates, separate labels and preserved controls")

for lang in ("it", "en"):
    html = template.render(preview_catalog=False, preview_fixture=True,
                           spotdl_official=False, spotdl_configuration_available=False,
                           ui_language=lang)
    expected, forbidden = (("Demo offline:", "Offline demo:") if lang == "it"
                           else ("Offline demo:", "Demo offline:"))
    assert f'<html lang="{lang}">' in html
    assert expected in html and forbidden not in html
    assert 'data-preview-fixture="true"' in html
print("PASS: offline fixture text follows the selected language")
