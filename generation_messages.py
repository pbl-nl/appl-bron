"""Identical provider messages for the interactive app and the evaluation runner."""
import base64
import hashlib
from pathlib import Path


def answer_messages(case, arm, root):
    root=Path(root).resolve()
    images=case.get("media_by_arm",{}).get(arm,case.get("media",{})).get("images",[])
    content=case.get("generation_query", case["query"])
    if images:
        content=[{"type":"text","text":case["query"]+"\nControleer de tabel/figuur aan deze oorspronkelijke pagina's."}]
        for source in images:
            path=(root/source["path"]).resolve()
            if not path.is_relative_to(root/"media_store/pages"):
                raise ValueError("Ongeldige bronpagina.")
            raw=path.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=source["sha256"]:
                raise ValueError("Bronafbeelding is gewijzigd; bereid de vraag opnieuw voor.")
            content.extend([{"type":"text","text":f"Bron [{source['reference_id']}], PDF-pagina {source['pdf_page']}"},
                            {"type":"image_url","image_url":{"url":"data:image/png;base64,"+base64.b64encode(raw).decode(),"detail":"high"}}])
    return [{"role":"system","content":case["prompts"][arm]},*case["history"],{"role":"user","content":content}]
