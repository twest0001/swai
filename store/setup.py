"""Build the swai-store modules from the same sources as the standalone scripts."""
from pathlib import Path
import shutil
from setuptools import setup

here = Path(__file__).resolve().parent
root = here.parent
name = "swai" if (root/"swai-store").exists() or (here/"swai-store").exists() else "swai"
# From a checkout the scripts and the licence sit one level up. The sdist carries copies.
for file in (name+"-store", name+"-archive", "LICENSE"):
    if (root/file).is_file():
        shutil.copyfile(root/file, here/file)
source = here/"build/generated"
source.mkdir(exist_ok=True, parents=True)
(source/"swai_store.py").write_bytes((here/(name+"-store")).read_bytes())
(source/"swai_archive.py").write_bytes((here/(name+"-archive")).read_bytes())
setup(py_modules=["swai_store", "swai_archive"], package_dir={"": str(source.relative_to(here))})
