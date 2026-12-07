"""Reversible copied-save directory isolation for a test-owned game process.

Original files are renamed as a whole on the same volume and never opened for
writing. The journal and generated copies survive failures for recovery.
"""
import json
from pathlib import Path
import shutil
import stat
import time
import uuid
from run_sky2_integration import inventory


def directory_identity(path):
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400 or
            not info.st_ino):
        raise ValueError('Ordinary directory with stable filesystem identity required')
    return [info.st_dev, info.st_ino]


def rename_for_isolation(source, destination):
    """Allow a short Windows sharing delay without replacing an occupied path."""
    deadline = time.monotonic() + 1
    while True:
        try:
            source.rename(destination)
            return
        except OSError as error:
            remaining = deadline - time.monotonic()
            if (getattr(error, 'winerror', None) not in (5, 32, 33) or remaining <= 0 or
                    not source.is_dir() or destination.exists() or destination.is_symlink()):
                raise
            time.sleep(min(.05, remaining))


def write_journal(path, contents):
    staged = path.with_name('.save-isolation-'+uuid.uuid4().hex+'.tmp')
    with staged.open('x', encoding='utf8') as stream:
        json.dump(contents, stream, indent=2)
        stream.write('\n')
    staged.replace(path)


def archive_isolated_copy(source, destination, original_parent):
    if (source.is_symlink() or source.is_junction() or source.resolve() != source or
            source.parent != original_parent or destination.exists() or destination.is_symlink() or
            destination.resolve().parent != destination.parent):
        raise ValueError('Generated-save archive path differs')
    # Check for links and junctions before shutil.move can copy across volumes.
    inventory(source)
    shutil.move(str(source), str(destination))


class SaveIsolation:
    def __init__(self, root, output, fixture=None):
        if Path(root).is_symlink() or (hasattr(Path(root), 'is_junction') and Path(root).is_junction()):
            raise ValueError('Save directory must not be a link or junction')
        self.root, self.output = Path(root).resolve(), Path(output).resolve()
        if self.root.is_symlink() or self.root == self.output or self.root in self.output.parents:
            raise ValueError('Save isolation requires separate real directories')
        token = uuid.uuid4().hex
        self.original = self.root.with_name('.fdkss-'+token+'.original')
        self.copy = self.root.with_name('.fdkss-'+token+'.copy')
        self.generated = self.root.with_name('.fdkss-'+token+'.generated')
        self.original_identity = directory_identity(self.root)
        self.copy_identity = None
        self.before = inventory(self.root)
        self.fixture = Path(fixture).resolve() if fixture is not None else self.root
        if not self.fixture.is_dir() or self.fixture == self.output or self.output in self.fixture.parents or self.fixture in self.output.parents:
            raise ValueError('Fixture must be an existing directory outside the output')
        if any(p.is_symlink() or (hasattr(p, 'is_junction') and p.is_junction()) for p in [self.fixture, *self.fixture.rglob('*')]):
            raise ValueError('Save fixture must not contain links or junctions')
        self.fixture_before = inventory(self.fixture)
        if not self.fixture_before:
            raise ValueError('Empty save fixture')
        self.moved_original = self.activated = False
        self.journal = self.output/'save-isolation.json'

    def record(self, state):
        contents = dict(version=2, state=state, root=str(self.root),
            original=str(self.original), copy=str(self.copy), generated=str(self.generated),
            original_inventory=self.before, fixture=str(self.fixture),
            fixture_inventory=self.fixture_before, original_identity=self.original_identity, copy_identity=self.copy_identity)
        write_journal(self.journal, contents)

    def activate(self):
        self.record('preparing')
        shutil.copytree(self.fixture, self.copy)
        if inventory(self.copy) != self.fixture_before or inventory(self.fixture) != self.fixture_before or inventory(self.root) != self.before:
            raise ValueError('Original save inventory changed before isolation')
        self.copy_identity = directory_identity(self.copy)
        if directory_identity(self.root) != self.original_identity:
            raise ValueError('Original save directory identity changed before isolation')
        self.record('prepared-copy')
        rename_for_isolation(self.root, self.original)
        self.moved_original = True
        self.record('original-renamed')
        rename_for_isolation(self.copy, self.root)
        self.activated = True
        self.record('active-copied-fixture')

    def restore(self):
        if self.moved_original:
            if directory_identity(self.original) != self.original_identity or inventory(self.original) != self.before:
                raise ValueError('Protected original directory changed; preserved all directories')
            if self.activated and not self.generated.exists():
                if self.copy_identity is not None and directory_identity(self.root) != self.copy_identity:
                    raise ValueError('Active copied directory changed identity')
                rename_for_isolation(self.root, self.generated)
            elif self.root.exists():
                raise ValueError('Unexpected save directory occupies original path')
            rename_for_isolation(self.original, self.root)
            self.moved_original = False
            self.record('original-restored')
        if directory_identity(self.root) != self.original_identity or inventory(self.root) != self.before:
            raise ValueError('Restored original inventory differs')
        for source, name in ((self.generated, 'generated-saves'), (self.copy, 'unused-copy')):
            if not source.exists():
                continue
            archive_isolated_copy(source, self.output/name, self.root.parent)
        if self.journal.exists():
            self.record('complete')
        return dict(originals_restored=True, activated=self.activated, generated_saves=str(self.output/'generated-saves'))
