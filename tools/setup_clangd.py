import json
import merden as m

project = m.PROJECT
pre, c, cpp, asm, _, _ = m.get_flags()
commands = []

for file in m.project_sources(project):
    is_cpp = file.suffix in (".cpp", ".cxx", ".cc")
    compiler = m.compiler_bin("g++" if is_cpp else "gcc")
    flags = asm if file.suffix == ".S" else cpp if is_cpp else c

    commands.append({
        "directory": str(project),
        "file": str(file),
        "arguments": [
            str(compiler),
            *pre,
            *flags,
            *m.project_inc(project),
            "-c",
            str(file)
        ]
    })

(project / "build").mkdir(exist_ok=True)
(project / "build" / "compile_commands.json").write_text(
    json.dumps(commands, indent=2),
    encoding="utf-8"
)

(m.ROOT / ".clangd").write_text("""
CompileFlags:
  CompilationDatabase: build
  Remove:
    - -mlongcalls
    - -fstrict-volatile-bitfields
    - -fno-tree-switch-conversion
    - -freorder-blocks
""", encoding="utf-8")

print("Clangd configured!")