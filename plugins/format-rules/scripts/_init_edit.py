#!/usr/bin/env python3
"""Surgical edits init.sh can't do reliably in bash: idempotent insertions into
existing Gradle/TOML/JS/JSON files. Each function is a no-op if its marker is
already present, so re-running init or update never duplicates a block.
"""
import json
import os
import re
import sys

MARKER = "format-rules"


def read(path):
    with open(path, encoding="utf-8") as handle:
        return handle.read()


def write(path, text):
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def wire_detekt_gradle(libs_versions_toml, build_gradle_kts, detekt_config_rel):
    text = read(libs_versions_toml)
    if "arturbosch.detekt" not in text:
        text = text.replace(
            "[versions]\n",
            '[versions]\ndetekt = "1.23.7"\n',
            1,
        )
        text = text.replace(
            "[plugins]\n",
            '[plugins]\ndetekt = { id = "io.gitlab.arturbosch.detekt", version.ref = "detekt" }\n',
            1,
        )
        write(libs_versions_toml, text)
        print(f"wrote detekt alias into {libs_versions_toml}")
    else:
        print(f"detekt alias already present in {libs_versions_toml}, left as-is")

    text = read(build_gradle_kts)
    if "libs.plugins.detekt" not in text:
        text = re.sub(
            r"(\n\)?\s*plugins \{\n)",
            r"\1    alias(libs.plugins.detekt) apply false\n",
            text,
            count=1,
        )
        block = (
            f"\n// {MARKER}: begin — applies detekt's naming ruleset to every subproject,\n"
            f"// pointed at the config init vendored into .format-rules/ (D4 in PLAN.md).\n"
            f"subprojects {{\n"
            f'    apply(plugin = "io.gitlab.arturbosch.detekt")\n'
            f"    extensions.configure<io.gitlab.arturbosch.detekt.extensions.DetektExtension> {{\n"
            f'        config.setFrom(files("{detekt_config_rel}"))\n'
            f"        buildUponDefaultConfig = true\n"
            f"    }}\n"
            f"}}\n"
            f"// {MARKER}: end\n"
        )
        text = text.rstrip("\n") + "\n" + block
        write(build_gradle_kts, text)
        print(f"wired detekt plugin into {build_gradle_kts}")
    else:
        print(f"detekt plugin already wired in {build_gradle_kts}, left as-is")


def wire_eslint_flat_config(eslint_config_path, fragment_rel):
    text = read(eslint_config_path)
    if "formatRules" in text:
        print(f"format-rules fragment already imported in {eslint_config_path}, left as-is")
        return

    import_line = f'import formatRules from "{fragment_rel}";\n'
    imports = list(re.finditer(r"^import .+\n", text, re.MULTILINE))
    if imports:
        insert_at = imports[-1].end()
        text = text[:insert_at] + import_line + text[insert_at:]
    else:
        text = import_line + "\n" + text

    array_open = re.search(r"^(const \w+|export default) = \[\n", text, re.MULTILINE)
    if not array_open:
        array_open = re.search(r"^export default \[\n", text, re.MULTILINE)
    if array_open:
        insert_at = array_open.end()
        text = text[:insert_at] + "  ...formatRules,\n" + text[insert_at:]
    else:
        print(
            f"warning: no array-based flat config found in {eslint_config_path} — "
            "added the import but could not splice in ...formatRules; add it to the "
            "exported config array by hand",
            file=sys.stderr,
        )

    write(eslint_config_path, text)
    print(f"wired format-rules eslint fragment into {eslint_config_path}")


def add_dev_dependency(package_json_path, name, version):
    with open(package_json_path, encoding="utf-8") as handle:
        data = json.load(handle)
    deps = data.setdefault("devDependencies", {})
    if name in deps:
        print(f"{name} already in {package_json_path} devDependencies, left as-is")
        return
    deps[name] = version
    with open(package_json_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")
    print(f"added {name} to {package_json_path} devDependencies")


COMMANDS = {
    "wire-detekt-gradle": wire_detekt_gradle,
    "wire-eslint-flat-config": wire_eslint_flat_config,
    "add-dev-dependency": add_dev_dependency,
}

if __name__ == "__main__":
    command, *args = sys.argv[1:]
    COMMANDS[command](*args)
