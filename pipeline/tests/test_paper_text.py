from libwalk_pipeline.paper_text import is_reference_list, without_references

BODY = "Turbulence in the stable boundary layer is intermittent. " * 200


def test_cuts_reference_list_at_the_end():
    md = f"# A paper\n\n{BODY}\n\n## References\n\n- Smith, J. et al. (2001) J. Atmos. Sci. 58, 1-10."
    assert without_references(md).endswith("intermittent.")


def test_keeps_text_when_the_heading_comes_first():
    md = f"## References\n\n- Smith (2001)\n\n## 1 Introduction\n\n{BODY}"
    assert without_references(md) == md


def test_reference_list_detected():
    cites = "\n\n".join(f"- [{i}] Author, A., et al. Title {i}. J. Appl. Meteor., 12, 100-110, 19{50 + i}." for i in range(30))
    assert is_reference_list(f"## Bibliography\n\n{cites}")


def test_paper_with_late_references_is_not_a_reference_list():
    md = f"# Paper\n\n{BODY}\n\n## References\n\n- Smith, J. et al. (2001) J. Atmos. Sci. 58, 1-10."
    assert not is_reference_list(md)


def test_documents_are_stored_compressed(tmp_path):
    from docling_core.types.doc import DoclingDocument
    from libwalk_pipeline.paper_text import DOC_SUFFIX, doc_key, read_document, write_document
    doc = DoclingDocument(name="x")
    doc.add_text(label="text", text="Turbulence and fog.")
    path = tmp_path / f"KEY00001{DOC_SUFFIX}"
    write_document(doc, path)
    assert path.read_bytes()[:4] == b"\x28\xb5\x2f\xfd"  # zstd's magic number
    assert read_document(path).export_to_dict() == doc.export_to_dict() and doc_key(path) == "KEY00001"
