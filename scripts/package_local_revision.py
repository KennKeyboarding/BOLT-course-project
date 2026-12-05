#!/usr/bin/env python3
"""Copy this repository into a new delivery directory and verify its ZIP.

  python3 scripts/package_local_revision.py --out-dir /path/to/submission \
      --zip /path/to/submission.zip
  python3 scripts/package_local_revision.py verify --zip /path/to/submission.zip

Nothing is deleted or overwritten. Outputs must be outside the source repository,
and the ZIP must also be outside the copied directory. Regular files and empty
directories are retained, including vendor archives, ELF files and image archives.
Symlinks and special files cause an explicit error rather than silently omitting
or following them. Verification really extracts the ZIP into a temporary directory
and checks every file's hash, size and permissions against PACKAGE_SHA256.json.
"""
import argparse
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

MANIFEST = 'PACKAGE_SHA256.json'
EXCLUDED_NAMES = {'.git', '__pycache__', '.DS_Store'}
CHUNK = 1024 * 1024


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(CHUNK), b''):
            digest.update(block)
    return digest.hexdigest()


def inside(path, directory):
    try:
        path.relative_to(directory)
        return True
    except ValueError:
        return False


def excluded(name):
    return name in EXCLUDED_NAMES or name.endswith('.pyc')


def inventory(root, apply_exclusions=True):
    files, directories = [], []
    def walk_error(error):
        raise error
    for parent, names, filenames in os.walk(root, followlinks=False, onerror=walk_error):
        names[:] = sorted(name for name in names
                          if not (apply_exclusions and excluded(name)))
        for name in names:
            path = Path(parent) / name
            if path.is_symlink() or not path.is_dir():
                raise ValueError(f'Unsupported directory or symlink: {path}')
            directories.append(path.relative_to(root).as_posix())
        for name in sorted(filenames):
            if apply_exclusions and excluded(name):
                continue
            path = Path(parent) / name
            if path.is_symlink() or not path.is_file():
                raise ValueError(f'Unsupported file or symlink: {path}')
            files.append(path.relative_to(root).as_posix())
    return sorted(files), sorted(directories)


def relative_name(name):
    if not isinstance(name, str) or not name or '\\' in name or '\x00' in name:
        raise ValueError(f'Invalid archive path: {name!r}')
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in ('', '.', '..') for part in name.split('/')):
        raise ValueError(f'Unsafe archive path: {name!r}')
    if path.as_posix() != name:
        raise ValueError(f'Non-canonical archive path: {name!r}')
    return name


def read_manifest(archive):
    members = archive.infolist()
    names = [item.filename for item in members]
    if len(names) != len(set(names)) or not names:
        raise ValueError('ZIP is empty or contains duplicate members')
    for name in names:
        relative_name(name[:-1] if name.endswith('/') else name)
    roots = {name.split('/', 1)[0] for name in names}
    if len(roots) != 1:
        raise ValueError('ZIP must contain exactly one root directory')
    root = roots.pop()
    manifest_name = root + '/' + MANIFEST
    if manifest_name not in names:
        raise ValueError(f'ZIP is missing {manifest_name}')
    manifest = json.loads(archive.read(manifest_name))
    if not isinstance(manifest, dict) or manifest.get('schema') != 1 or manifest.get('root_name') != root:
        raise ValueError('Unsupported manifest schema or root name')
    if not isinstance(manifest.get('files'), dict) or not isinstance(manifest.get('directories'), dict):
        raise ValueError('Manifest must list files and directories')
    for name, details in manifest['files'].items():
        relative_name(name)
        if name == MANIFEST or not isinstance(details, dict):
            raise ValueError('Manifest must not hash itself')
        if not isinstance(details.get('size'), int) or details['size'] < 0:
            raise ValueError(f'Invalid file size for {name}')
        digest = details.get('sha256')
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in '0123456789abcdef' for c in digest):
            raise ValueError(f'Invalid SHA-256 for {name}')
    for name in manifest['directories']:
        relative_name(name)
    modes = [manifest.get('root_mode')]
    modes += list(manifest['directories'].values())
    modes += [details.get('mode') for details in manifest['files'].values()]
    if any(not isinstance(mode, int) or mode < 0 or mode > 0o777 for mode in modes):
        raise ValueError('Invalid permission mode in manifest')
    expected = {root + '/', manifest_name}
    expected.update(root + '/' + name for name in manifest['files'])
    expected.update(root + '/' + name + '/' for name in manifest['directories'])
    if set(names) != expected:
        raise ValueError('ZIP members differ from the complete manifest inventory')
    if manifest.get('file_count') != len(manifest['files']):
        raise ValueError('Manifest file count is inconsistent')
    if manifest.get('file_bytes') != sum(item['size'] for item in manifest['files'].values()):
        raise ValueError('Manifest total file size is inconsistent')
    return manifest, members


def verify_archive(zip_path):
    """Validate ZIP inventory, extract it, then independently hash extracted files."""
    with zipfile.ZipFile(zip_path, 'r') as archive:
        manifest, members = read_manifest(archive)
        with tempfile.TemporaryDirectory(prefix='.verify-local-package-', dir=zip_path.parent) as temporary:
            temporary = Path(temporary)
            for member in members:
                kind = stat.S_IFMT(member.external_attr >> 16)
                allowed = (0, stat.S_IFDIR) if member.is_dir() else (0, stat.S_IFREG)
                if kind not in allowed:
                    raise ValueError(f'Unsupported ZIP entry type: {member.filename}')
                target = temporary.joinpath(*PurePosixPath(member.filename).parts)
                if member.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with archive.open(member) as source, target.open('xb') as output:
                        shutil.copyfileobj(source, output, CHUNK)
                    os.chmod(target, (member.external_attr >> 16) & 0o777)
            root = temporary / manifest['root_name']
            files, directories = inventory(root, apply_exclusions=False)
            if set(files) != set(manifest['files']) | {MANIFEST} or set(directories) != set(manifest['directories']):
                raise ValueError('Extracted directory inventory differs from manifest')
            for name, expected in manifest['files'].items():
                path = root / name
                observed = path.stat()
                if observed.st_size != expected['size']:
                    raise ValueError(f'Extracted file size mismatch: {name}')
                if stat.S_IMODE(observed.st_mode) != expected['mode']:
                    raise ValueError(f'Extracted file permissions mismatch: {name}')
                if sha256(path) != expected['sha256']:
                    raise ValueError(f'Extracted file SHA-256 mismatch: {name}')
            # Directory modes are checked against the archive metadata. They are
            # not applied to the temporary tree, so read-only directories cannot
            # prevent extraction or cleanup of our own temporary files.
            expected_modes = {manifest['root_name'] + '/': manifest['root_mode']}
            expected_modes.update({manifest['root_name'] + '/' + name + '/': mode
                                   for name, mode in manifest['directories'].items()})
            for member in members:
                if member.is_dir() and ((member.external_attr >> 16) & 0o777) != expected_modes[member.filename]:
                    raise ValueError(f'Directory permissions mismatch: {member.filename}')
    return {'verified': True, 'zip': str(zip_path), 'root_name': manifest['root_name'],
            'files_verified': manifest['file_count'], 'file_bytes': manifest['file_bytes'],
            'manifest_self_hash_excluded': True, 'extracted_for_verification': True}


def package(out_dir, zip_path):
    source = Path(__file__).resolve().parents[1]
    # Check before resolving so an existing dangling symlink is also refused.
    for path in (out_dir, zip_path):
        if os.path.lexists(path):
            raise FileExistsError(f'Refusing to overwrite existing output: {path}')
    out_dir, zip_path = out_dir.resolve(), zip_path.resolve()
    if (inside(out_dir, source) or inside(zip_path, source)
            or inside(zip_path, out_dir) or inside(out_dir, zip_path)):
        raise ValueError('Output directory and ZIP must be outside the repository; ZIP must be outside the copied directory')
    if os.path.lexists(source / MANIFEST):
        raise FileExistsError(f'Source already contains reserved manifest name: {MANIFEST}')
    files, directories = inventory(source)
    print(f'Copying {len(files)} files into a new delivery directory.', file=sys.stderr, flush=True)
    out_dir.parent.mkdir(parents=True, exist_ok=True)
    zip_path.parent.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir()  # Fails on races as well as ordinary existing outputs.
    for name in directories:
        (out_dir / name).mkdir(parents=True, exist_ok=True)
    for name in files:
        origin = source / name
        before = origin.stat()
        shutil.copy2(origin, out_dir / name)
        after = origin.stat()
        if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise RuntimeError(f'Source changed during copying: {name}; partial output retained')
        os.chmod(out_dir / name, stat.S_IMODE(before.st_mode) & 0o777)
    manifest = {
        'schema': 1,
        'root_name': out_dir.name,
        'root_mode': stat.S_IMODE(source.stat().st_mode) & 0o777,
        'excluded': ['.git', '__pycache__', '*.pyc', '.DS_Store'],
        'files': {},
        'directories': {name: stat.S_IMODE((source / name).stat().st_mode) & 0o777
                        for name in directories},
        'file_count': len(files),
        'file_bytes': 0,
    }
    print('Hashing all copied files; the manifest does not hash itself.', file=sys.stderr, flush=True)
    for name in files:
        path = out_dir / name
        attributes = path.stat()
        manifest['files'][name] = {'sha256': sha256(path), 'size': attributes.st_size,
                                   'mode': stat.S_IMODE(attributes.st_mode)}
        manifest['file_bytes'] += attributes.st_size
    (out_dir / MANIFEST).write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + '\n', encoding='utf-8')
    os.chmod(out_dir / MANIFEST, 0o644)
    for name in sorted(directories, key=lambda item: len(PurePosixPath(item).parts), reverse=True):
        os.chmod(out_dir / name, manifest['directories'][name])
    os.chmod(out_dir, manifest['root_mode'])
    print('Creating ZIP, storing .gz files without recompression.', file=sys.stderr, flush=True)
    with zipfile.ZipFile(zip_path, 'x', compression=zipfile.ZIP_DEFLATED,
                         compresslevel=6, allowZip64=True, strict_timestamps=False) as archive:
        archive.write(out_dir, out_dir.name + '/', compress_type=zipfile.ZIP_STORED)
        for name in directories:
            archive.write(out_dir / name, out_dir.name + '/' + name + '/', compress_type=zipfile.ZIP_STORED)
        for name in [*files, MANIFEST]:
            method = zipfile.ZIP_STORED if name.lower().endswith('.gz') else zipfile.ZIP_DEFLATED
            archive.write(out_dir / name, out_dir.name + '/' + name, compress_type=method)
    print('Extracting the completed ZIP and checking every file.', file=sys.stderr, flush=True)
    result = verify_archive(zip_path)
    result['out_dir'] = str(out_dir)
    result['zip_bytes'] = zip_path.stat().st_size
    result['manifest_sha256'] = sha256(out_dir / MANIFEST)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('action', choices=('package', 'verify'), nargs='?', default='package')
    parser.add_argument('--out-dir', type=Path, help='New copied delivery directory; must not exist')
    parser.add_argument('--zip', type=Path, required=True, help='New ZIP path, or an existing ZIP for verify')
    args = parser.parse_args()
    if args.action == 'package' and args.out_dir is None:
        parser.error('--out-dir is required when packaging')
    if args.action == 'verify' and args.out_dir is not None:
        parser.error('verify uses a temporary extraction directory; omit --out-dir')
    try:
        result = (package(args.out_dir.expanduser(), args.zip.expanduser()) if args.action == 'package'
                  else verify_archive(args.zip.expanduser().resolve()))
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile) as error:
        parser.exit(1, f'Packaging or verification failed: {error}\nExisting sources and partial outputs were retained.\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
