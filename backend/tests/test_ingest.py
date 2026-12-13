import pytest

from app.pipeline.ingest import CorruptFileError, UnsupportedFileError, inspect_bytes, store_bytes


@pytest.mark.parametrize("head,name,expected", [
    (b"%PDF-1.7 ...", "a.pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n....", "a.png", "image"),
    (b"\xff\xd8\xff\xe0....", "a.jpg", "image"),
    (b"II*\x00....", "a.tiff", "image"),
    (b"PK\x03\x04....", "a.xlsx", "xlsx"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1....", "a.xls", "xls"),
    (b"invoice,total\nA1,10\n", "a.csv", "csv"),
])
def test_sniff_by_content(head, name, expected):
    assert inspect_bytes(head, name).file_type == expected


def test_extension_lies_is_rejected():
    with pytest.raises(CorruptFileError):
        inspect_bytes(b"this is not a pdf", "fake.pdf")


def test_unsupported_type():
    with pytest.raises(UnsupportedFileError):
        inspect_bytes(b"MZ\x90\x00", "virus.exe")


def test_empty_file():
    with pytest.raises(CorruptFileError):
        inspect_bytes(b"", "a.pdf")


def test_zip_that_is_not_xlsx():
    with pytest.raises(UnsupportedFileError):
        inspect_bytes(b"PK\x03\x04....", "archive.zip")


def test_hash_is_stable():
    assert inspect_bytes(b"%PDF-1", "a.pdf").sha256 == inspect_bytes(b"%PDF-1", "b.pdf").sha256


def test_store_uses_random_name(tmp_path):
    p = store_bytes(b"x", tmp_path, "../../etc/passwd.pdf")
    assert p.parent == tmp_path and "passwd" not in p.name and p.suffix == ".pdf"
