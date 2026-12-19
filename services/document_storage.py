"""Private student document storage with optional Supabase Storage integration.

The service-role key is read only by the Flask server and is never returned to
clients. When Supabase is not configured, files stay outside Flask's static root
in the application's existing private uploads directory.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

from flask import current_app


class DocumentStorageError(RuntimeError):
    pass


def supabase_configured():
    return bool(current_app.config.get('SUPABASE_URL') and current_app.config.get('SUPABASE_SERVICE_ROLE_KEY'))


def _bucket():
    return current_app.config.get('SUPABASE_STUDENT_DOCUMENTS_BUCKET') or 'student-documents'


def _request(path, method='GET', payload=None, mime_type=None):
    base = current_app.config['SUPABASE_URL']
    key = current_app.config['SUPABASE_SERVICE_ROLE_KEY']
    url = f"{base}/storage/v1/{path.lstrip('/')}"
    body = json.dumps(payload).encode('utf-8') if payload is not None else None
    headers = {'apikey': key, 'Authorization': f'Bearer {key}'}
    if body is not None:
        headers['Content-Type'] = 'application/json'
    if mime_type:
        headers['Content-Type'] = mime_type
    request = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.read(), response.headers.get('Content-Type', '')
    except urllib.error.HTTPError as exc:
        detail = exc.read(512).decode('utf-8', errors='replace')
        raise DocumentStorageError(f"Supabase Storage returned HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise DocumentStorageError('Supabase Storage could not be reached. Check the server configuration and network.') from exc


def ensure_private_bucket():
    """Create the configured bucket if missing and refuse to use a public bucket."""
    bucket = urllib.parse.quote(_bucket(), safe='')
    try:
        raw, _ = _request(f'bucket/{bucket}')
        metadata = json.loads(raw or b'{}')
    except DocumentStorageError as exc:
        if 'HTTP 404' not in str(exc):
            raise
        raw, _ = _request('bucket', method='POST', payload={
            'id': _bucket(), 'name': _bucket(), 'public': False,
            'file_size_limit': 16 * 1024 * 1024,
            'allowed_mime_types': ['application/pdf', 'image/jpeg', 'image/png'],
        })
        metadata = json.loads(raw or b'{}')
    if metadata.get('public') is True:
        raise DocumentStorageError('The configured Supabase student document bucket is public. Set it to private before uploading.')


def put_object(path, contents, mime_type):
    ensure_private_bucket()
    object_path = urllib.parse.quote(path.replace('\\', '/'), safe='/')
    bucket = urllib.parse.quote(_bucket(), safe='')
    # Binary uploads use the original file bytes, never base64 or JSON encoding.
    base = current_app.config['SUPABASE_URL']
    key = current_app.config['SUPABASE_SERVICE_ROLE_KEY']
    url = f'{base}/storage/v1/object/{bucket}/{object_path}'
    req = urllib.request.Request(url, data=contents, headers={
        'apikey': key, 'Authorization': f'Bearer {key}', 'Content-Type': mime_type,
        'x-upsert': 'false',
    }, method='POST')
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            response.read()
    except urllib.error.HTTPError as exc:
        detail = exc.read(512).decode('utf-8', errors='replace')
        raise DocumentStorageError(f"Supabase Storage upload failed (HTTP {exc.code}): {detail}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise DocumentStorageError('Supabase Storage upload failed because the service could not be reached.') from exc


def get_object(path):
    object_path = urllib.parse.quote(path.replace('\\', '/'), safe='/')
    bucket = urllib.parse.quote(_bucket(), safe='')
    return _request(f'object/{bucket}/{object_path}')


def create_signed_url(path, expires_in=60, download_name=None):
    object_path = urllib.parse.quote(path.replace('\\', '/'), safe='/')
    bucket = urllib.parse.quote(_bucket(), safe='')
    payload = {'expiresIn': int(expires_in)}
    if download_name:
        payload['download'] = download_name
    raw, _ = _request(f'object/sign/{bucket}/{object_path}', method='POST', payload=payload)
    response = json.loads(raw or b'{}')
    signed = response.get('signedURL') or response.get('signedUrl')
    if not signed:
        raise DocumentStorageError('Supabase Storage did not return a signed document URL.')
    if signed.startswith('http://') or signed.startswith('https://'):
        return signed
    return f"{current_app.config['SUPABASE_URL']}/storage/v1{signed if signed.startswith('/') else '/' + signed}"


def delete_object(path):
    object_path = urllib.parse.quote(path.replace('\\', '/'), safe='/')
    bucket = urllib.parse.quote(_bucket(), safe='')
    _request(f'object/{bucket}', method='DELETE', payload={'prefixes': [object_path]})
