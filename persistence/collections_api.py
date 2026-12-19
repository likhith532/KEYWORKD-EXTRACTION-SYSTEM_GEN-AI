"""Persistent research collection API.

Collections group existing documents without copying their content. All operations
are optional and become available only when DATABASE_URL is configured.
"""
import os

from flask import Blueprint, jsonify, request
from sqlalchemy import func, select

collections_bp = Blueprint("collections", __name__)


def _storage_disabled():
    return not os.getenv("DATABASE_URL", "").strip()


def _serialize_collection(session, collection, *, include_documents=False):
    from persistence.models import CollectionDocument, Document
    count = session.scalar(
        select(func.count(CollectionDocument.document_id)).where(
            CollectionDocument.collection_id == collection.id
        )
    ) or 0
    result = {
        "collection_id": collection.id,
        "name": collection.name,
        "description": collection.description,
        "document_count": int(count),
        "created_at": collection.created_at.isoformat() if collection.created_at else None,
    }
    if include_documents:
        documents = session.scalars(
            select(Document)
            .join(CollectionDocument, CollectionDocument.document_id == Document.id)
            .where(CollectionDocument.collection_id == collection.id)
            .order_by(Document.created_at.desc(), Document.id.desc())
        ).all()
        result["documents"] = [{
            "document_id": doc.id,
            "title": doc.title,
            "source_type": doc.source_type,
            "character_count": len(doc.content or ""),
            "created_at": doc.created_at.isoformat() if doc.created_at else None,
        } for doc in documents]
    return result


@collections_bp.get("/api/collections")
def list_collections():
    if _storage_disabled():
        return jsonify({"success": True, "enabled": False, "collections": []})
    try:
        from persistence.database import session_scope
        from persistence.models import Collection
        with session_scope() as session:
            rows = session.scalars(
                select(Collection).order_by(Collection.created_at.desc(), Collection.id.desc())
            ).all()
            return jsonify({"success": True, "enabled": True,
                            "collections": [_serialize_collection(session, row) for row in rows]})
    except Exception:
        return jsonify({"success": False, "error": "Collections are temporarily unavailable."}), 503


@collections_bp.post("/api/collections")
def create_collection():
    if _storage_disabled():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"success": False, "error": "A JSON object is required."}), 400
    name = data.get("name")
    description = data.get("description")
    if not isinstance(name, str) or not name.strip():
        return jsonify({"success": False, "error": "Collection name is required."}), 400
    name = name.strip()
    if len(name) > 160:
        return jsonify({"success": False, "error": "Collection name must be 160 characters or fewer."}), 400
    if description is not None and not isinstance(description, str):
        return jsonify({"success": False, "error": "Description must be a string."}), 400
    description = description.strip() or None if isinstance(description, str) else None
    try:
        from persistence.database import session_scope
        from persistence.models import Collection
        with session_scope() as session:
            existing = session.scalar(select(Collection).where(func.lower(Collection.name) == name.casefold()))
            if existing:
                return jsonify({"success": False, "error": "A collection with this name already exists."}), 409
            collection = Collection(name=name, description=description)
            session.add(collection)
            session.flush()
            result = _serialize_collection(session, collection)
        return jsonify({"success": True, "collection": result}), 201
    except Exception:
        return jsonify({"success": False, "error": "Collection could not be created."}), 503


@collections_bp.get("/api/collections/<int:collection_id>")
def get_collection(collection_id):
    if _storage_disabled():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.models import Collection
        with session_scope() as session:
            collection = session.get(Collection, collection_id)
            if collection is None:
                return jsonify({"success": False, "error": "Collection not found."}), 404
            return jsonify({"success": True, "collection": _serialize_collection(
                session, collection, include_documents=True
            )})
    except Exception:
        return jsonify({"success": False, "error": "Collection details are temporarily unavailable."}), 503


@collections_bp.patch("/api/collections/<int:collection_id>")
def update_collection(collection_id):
    if _storage_disabled():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({"success": False, "error": "A non-empty JSON object is required."}), 400
    if set(data) - {"name", "description"}:
        return jsonify({"success": False, "error": "Only name and description can be updated."}), 400
    name = data.get("name")
    description = data.get("description")
    if "name" in data and (not isinstance(name, str) or not name.strip() or len(name.strip()) > 160):
        return jsonify({"success": False, "error": "Name must contain 1–160 characters."}), 400
    if "description" in data and description is not None and not isinstance(description, str):
        return jsonify({"success": False, "error": "Description must be a string or null."}), 400
    try:
        from persistence.database import session_scope
        from persistence.models import Collection
        with session_scope() as session:
            collection = session.get(Collection, collection_id)
            if collection is None:
                return jsonify({"success": False, "error": "Collection not found."}), 404
            if "name" in data:
                clean_name = name.strip()
                duplicate = session.scalar(select(Collection).where(
                    func.lower(Collection.name) == clean_name.casefold(),
                    Collection.id != collection_id,
                ))
                if duplicate:
                    return jsonify({"success": False, "error": "A collection with this name already exists."}), 409
                collection.name = clean_name
            if "description" in data:
                collection.description = description.strip() or None if isinstance(description, str) else None
            session.flush()
            result = _serialize_collection(session, collection)
        return jsonify({"success": True, "collection": result})
    except Exception:
        return jsonify({"success": False, "error": "Collection could not be updated."}), 503


@collections_bp.delete("/api/collections/<int:collection_id>")
def delete_collection(collection_id):
    if _storage_disabled():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.models import Collection
        with session_scope() as session:
            collection = session.get(Collection, collection_id)
            if collection is None:
                return jsonify({"success": False, "error": "Collection not found."}), 404
            session.delete(collection)
        return jsonify({"success": True, "deleted": True, "collection_id": collection_id})
    except Exception:
        return jsonify({"success": False, "error": "Collection could not be deleted."}), 503


@collections_bp.post("/api/collections/<int:collection_id>/documents")
def add_document_to_collection(collection_id):
    if _storage_disabled():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    data = request.get_json(silent=True)
    document_id = data.get("document_id") if isinstance(data, dict) else None
    if isinstance(document_id, bool) or not isinstance(document_id, int) or document_id < 1:
        return jsonify({"success": False, "error": "A positive integer document_id is required."}), 400
    try:
        from persistence.database import session_scope
        from persistence.models import Collection, CollectionDocument, Document
        with session_scope() as session:
            collection = session.get(Collection, collection_id)
            if collection is None:
                return jsonify({"success": False, "error": "Collection not found."}), 404
            if session.get(Document, document_id) is None:
                return jsonify({"success": False, "error": "Document not found."}), 404
            link = session.get(CollectionDocument, (collection_id, document_id))
            created = link is None
            if created:
                session.add(CollectionDocument(collection_id=collection_id, document_id=document_id))
                session.flush()
            result = _serialize_collection(session, collection)
        return jsonify({"success": True, "created": created, "collection": result}), (201 if created else 200)
    except Exception:
        return jsonify({"success": False, "error": "Document could not be added to the collection."}), 503


@collections_bp.delete("/api/collections/<int:collection_id>/documents/<int:document_id>")
def remove_document_from_collection(collection_id, document_id):
    if _storage_disabled():
        return jsonify({"success": False, "error": "Persistent storage is not configured."}), 503
    try:
        from persistence.database import session_scope
        from persistence.models import Collection, CollectionDocument
        with session_scope() as session:
            collection = session.get(Collection, collection_id)
            if collection is None:
                return jsonify({"success": False, "error": "Collection not found."}), 404
            link = session.get(CollectionDocument, (collection_id, document_id))
            if link is None:
                return jsonify({"success": False, "error": "Document is not in this collection."}), 404
            session.delete(link)
            session.flush()
            result = _serialize_collection(session, collection)
        return jsonify({"success": True, "removed": True, "collection": result})
    except Exception:
        return jsonify({"success": False, "error": "Document could not be removed from the collection."}), 503
