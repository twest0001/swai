"""Build the modules from the same sources as the standalone CLI."""
from pathlib import Path
from setuptools import setup

source = Path("build/generated")
source.mkdir(exist_ok=True, parents=True)
name = "swai" if Path("swai-archive").exists() else "swai"
code = Path(name).read_text(encoding="utf-8")
i = code.index("def archive_tools():")
j = code.index("def backup(", i)
code = code[:i] + """def archive_tools():
    import swai_archive
    return vars(swai_archive)


""" + code[j:]
i = code.index("def agent_tools():")
j = code.index("def init(", i)
code = code[:i] + """def agent_tools():
    import swai_agent
    return vars(swai_agent)


""" + code[j:]
code = code.replace('if __name__ == "__main__":', "def entry():")
(source/"swai_cli.py").write_text(code, encoding="utf-8")
(source/"swai_archive.py").write_bytes(Path(name+"-archive").read_bytes())
(source/"swai_agent.py").write_bytes(Path(name+"-agent").read_bytes())
(source/"swai_store.py").write_bytes(Path(name+"-store").read_bytes())
guide = source/"swai_guide"
guide.mkdir(exist_ok=True)
(guide/"__init__.py").write_bytes(b"")
(guide/"AGENTS.md").write_bytes(Path("AGENTS.md").read_bytes())
setup(packages=["swai_guide"], package_data={"swai_guide":["AGENTS.md"]}, py_modules=["swai_cli", "swai_archive", "swai_agent", "swai_store"], package_dir={"": str(source)})
