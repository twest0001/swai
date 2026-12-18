"""Build the swai modules from the same sources as the standalone CLI. The storage add-on is store/."""
from pathlib import Path
from setuptools import setup

source = Path("build/generated")
source.mkdir(exist_ok=True, parents=True)
name = "swai" if Path("swai-agent").exists() else "swai"
code = Path(name).read_text(encoding="utf-8")
i = code.index("def agent_tools():")
j = code.index("def init(", i)
code = code[:i] + """def agent_tools():
    import swai_agent
    return vars(swai_agent)


""" + code[j:]
code = code.replace('if __name__ == "__main__":', "def entry():")
(source/"swai_cli.py").write_text(code, encoding="utf-8")
(source/"swai_agent.py").write_bytes(Path(name+"-agent").read_bytes())
guide = source/"swai_guide"
guide.mkdir(exist_ok=True)
(guide/"__init__.py").write_bytes(b"")
(guide/"AGENTS.md").write_bytes(Path("AGENTS.md").read_bytes())
setup(packages=["swai_guide"], package_data={"swai_guide":["AGENTS.md"]}, py_modules=["swai_cli", "swai_agent"], package_dir={"": str(source)})
