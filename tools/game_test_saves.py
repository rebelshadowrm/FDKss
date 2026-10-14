"""Reversible copied-save directory isolation for a test-owned game process.

Original files are renamed as a whole on the same volume and never opened for
writing. The journal and generated copies survive failures for manual recovery.
"""
import json
from pathlib import Path
import shutil
import uuid
from run_sky2_integration import inventory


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
        self.journal.write_text(json.dumps(dict(state=state, root=str(self.root),
            original=str(self.original), copy=str(self.copy), generated=str(self.generated),
            original_inventory=self.before, fixture=str(self.fixture),
            fixture_inventory=self.fixture_before), indent=2)+'\n', encoding='utf8')

    def activate(self):
        self.record('preparing')
        shutil.copytree(self.fixture, self.copy)
        if inventory(self.copy) != self.fixture_before or inventory(self.fixture) != self.fixture_before or inventory(self.root) != self.before:
            raise ValueError('Original save inventory changed before isolation')
        self.root.rename(self.original)
        self.moved_original = True
        self.record('original-renamed')
        self.copy.rename(self.root)
        self.activated = True
        self.record('active-copied-fixture')

    def restore(self):
        if not self.moved_original: return dict(originals_restored=True, activated=False)
        if inventory(self.original) != self.before:
            raise ValueError('Protected original directory changed; preserved all directories')
        if self.activated:
            self.root.rename(self.generated)
        elif self.root.exists():
            raise ValueError('Unexpected save directory occupies original path')
        self.original.rename(self.root)
        self.moved_original = False
        self.record('original-restored')
        if inventory(self.root) != self.before:
            raise ValueError('Restored original inventory differs')
        if self.generated.exists():
            # Cross-volume move only for this exact task-created directory and
            # a new child of the evidence directory; no shell-built deletion.
            destination = self.output/'generated-saves'
            if self.generated.resolve().parent != self.root.parent or destination.exists() or destination.resolve().parent != self.output:
                raise ValueError('Generated-save archive path differs')
            shutil.move(str(self.generated), str(destination))
        self.record('complete')
        return dict(originals_restored=True, activated=self.activated, generated_saves=str(self.output/'generated-saves'))
