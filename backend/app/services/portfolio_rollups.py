"""Tier 1 project summaries link only to validated Tier 2 inspection chunks."""
from collections import defaultdict
from hashlib import sha256
import json
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.embedding_service import EvidenceError
from app.models.records import Project
from app.services.intelligence_analytics import theme
from app.services.risk_service import evaluate_finance
from app.repositories.vector_repository import vector_operation

COLLECTION = "portfolio_rollups_v1"
MACRO = re.compile(r"\b(portfolio|districts?|systemic|clusters?|across projects|bottlenecks?|statewide)\b",re.I)


def inventory(index, records, day, since=None):
    groups = defaultdict(list)
    for passage, meta in records.values():
        cutoff = meta["date_ordinal"]
        if (cutoff and cutoff <= day.toordinal() and (since is None or cutoff >= since.toordinal())
                and meta["external_project_id"] and meta["association_status"] != "UNRESOLVED"):
            groups[meta["external_project_id"]].append((passage,meta))
    result = {}
    with Session(index.engine) as session:
        for p in session.scalars(select(Project).where(Project.external_id.in_(groups)).order_by(Project.external_id)):
            group = groups[p.external_id]
            finance = evaluate_finance(session,p,day,[])
            themes = sorted({t for passage,_ in group if (t := theme(passage))})
            evidence = sorted({m["evidence_id"] for _,m in group})
            data = dict(project_id=p.external_id,district=p.district or "",review_date=day.isoformat(),
                coverage=finance.coverage,approved_rupees=finance.approved_rupees,spent_rupees=finance.spent_rupees,
                blocker_themes=", ".join(themes),linked_evidence_ids=evidence,
                financial_evidence_ids=sorted({r.evidence_id for r in finance.citations}))
            serialized = json.dumps(data,ensure_ascii=False,sort_keys=True)
            key = sha256(serialized.encode()).hexdigest()
            summary = (f"{p.external_id} {p.district or ''}. Themes: {data['blocker_themes']}. "
                       f"Approved rupees {finance.approved_rupees}. Spent rupees {finance.spent_rupees}. Coverage {finance.coverage}.")
            result[key] = (summary,dict(provenance=COLLECTION,cutoff=day.toordinal(),project_id=p.external_id,
                                        district=p.district or "",facts=serialized))
    return result


def collection(index, create=False):
    client = index.vectors.client
    with vector_operation():
        if create:
            return client.get_or_create_collection(COLLECTION,embedding_function=None,
                metadata={"fingerprint":index.encoder.fingerprint()},configuration={"hnsw":{"space":"cosine"}})
        if not any(c.name==COLLECTION for c in client.list_collections()):
            return None
        return client.get_collection(COLLECTION,embedding_function=None)


def publish(index, records):
    day = index.encoder.settings.review_date
    values = inventory(index,records,day)
    store = collection(index,True)
    if store.metadata.get("fingerprint")!=index.encoder.fingerprint():
        raise EvidenceError("INCOMPATIBLE_INDEX")
    with vector_operation():
        existing = set(store.get(where={"cutoff":day.toordinal()},include=[])["ids"])
        pending = sorted(values.keys()-existing)
        batch = index.encoder.settings.embedding_batch_size
        for offset in range(0,len(pending),batch):
            ids = pending[offset:offset+batch]
            texts,meta = zip(*(values[k] for k in ids))
            store.upsert(ids=ids,documents=list(texts),metadatas=list(meta),embeddings=index.encoder.encode(list(texts)))
        if obsolete := existing-values.keys():
            store.delete(ids=sorted(obsolete))


def linked(index, records, day, since, query_vector, limit):
    values = inventory(index,records,day,since)
    if not values:
        return set()
    store = collection(index)
    # Revalidate every key against the dated source inventory before trusting cached vectors.
    with vector_operation():
        cached = set(store.get(ids=list(values),include=[])["ids"]) if store is not None else set()
        if cached == values.keys() and store.metadata.get("fingerprint")==index.encoder.fingerprint():
            ranked = store.query(query_embeddings=query_vector,ids=sorted(cached),n_results=min(limit,len(cached)),
                                 include=["distances"])["ids"][0]
        else:
            # Historical replay computes embeddings in memory. MCP never updates either collection.
            ids = sorted(values)
            vectors = index.encoder.encode([values[k][0] for k in ids])
            scored = [(sum(a*b for a,b in zip(query_vector[0],vector,strict=True)),key)
                      for key,vector in zip(ids,vectors,strict=True)]
            ranked = [k for _,k in sorted(scored,reverse=True)[:limit]]
    return {eid for k in ranked for eid in json.loads(values[k][1]["facts"])["linked_evidence_ids"]}
