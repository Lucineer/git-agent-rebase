from setuptools import setup
setup(name="git-agent-rebase", version="0.1.0", py_modules=["agent-rebase"],
      entry_points={"console_scripts": ["git-agent-rebase=agent-rebase:main"]})
