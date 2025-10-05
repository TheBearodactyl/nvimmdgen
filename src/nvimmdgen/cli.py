import questionary
from pathlib import Path
from datetime import datetime
import os
import platform
import subprocess
import json
import tempfile


def get_nvim_data_path():
    system = platform.system()

    if system == "Windows":
        base_path = os.path.expandvars("%LOCALAPPDATA%")
        return Path(base_path) / "nvim-data"
    elif system == "Darwin":
        return Path.home() / ".local" / "share" / "nvim"
    else:
        return Path.home() / ".local" / "share" / "nvim"


def get_lazy_data_path():
    return get_nvim_data_path() / "lazy"


def get_mason_path():
    return get_nvim_data_path() / "mason"


def detect_installed_plugins():
    lazy_path = get_lazy_data_path()

    if not lazy_path.exists():
        print(f"\nWarning: Lazy.nvim data directory not found at: {lazy_path}")
        return []

    plugins = []

    for item in lazy_path.iterdir():
        if item.is_dir() and not item.name.startswith("."):
            if item.name == "lazy.nvim":
                continue

            plugin_name = item.name
            description = ""
            git_config = item / ".git" / "config"

            if git_config.exists():
                try:
                    with open(git_config, "r") as f:
                        content = f.read()
                        for line in content.split("\n"):
                            if "url = " in line:
                                url = line.split("url = ")[1].strip()
                                if "github.com" in url:
                                    parts = url.replace(".git", "").split("/")
                                    if len(parts) >= 2:
                                        plugin_name = f"{parts[-2]}/{parts[-1]}"
                                break
                except Exception:
                    pass

            for readme_name in ["README.md", "readme.md", "README"]:
                readme_path = item / readme_name
                if readme_path.exists():
                    try:
                        with open(
                            readme_path, "r", encoding="utf-8", errors="ignore"
                        ) as f:
                            lines = f.readlines()
                            for line in lines[:20]:
                                line = line.strip()
                                if (
                                    line
                                    and not line.startswith("#")
                                    and not line.startswith("![")
                                ):
                                    description = line[:150]
                                    if len(line) > 150:
                                        description += "..."
                                    break
                    except Exception:
                        pass
                    break

            plugins.append(
                {"name": plugin_name, "description": description, "path": str(item)}
            )

    plugins.sort(key=lambda x: x["name"].lower())

    return plugins


def detect_mason_lsp_servers():
    mason_path = get_mason_path()
    packages_path = mason_path / "packages"

    if not packages_path.exists():
        print(f"\nWarning: Mason packages directory not found at: {packages_path}")
        return []

    lsp_servers = []

    known_lsp_patterns = [
        "language-server",
        "lsp",
        "-ls",
        "langserver",
        "typescript",
        "rust-analyzer",
        "pyright",
        "lua-language-server",
        "clangd",
        "gopls",
        "jdtls",
        "vscode-",
        "intelephense",
        "bashls",
        "jsonls",
        "yamlls",
        "cssls",
        "html",
        "tailwindcss",
        "emmet",
        "prismals",
        "graphql",
        "svelte",
        "vuels",
        "angularls",
    ]

    for item in packages_path.iterdir():
        if item.is_dir() and not item.name.startswith("."):
            package_name = item.name

            is_lsp = any(
                pattern in package_name.lower() for pattern in known_lsp_patterns
            )

            if is_lsp:
                display_name = package_name
                metadata_file = item / "mason.json"

                if metadata_file.exists():
                    try:
                        with open(metadata_file, "r") as f:
                            metadata = json.load(f)
                            if "name" in metadata:
                                display_name = metadata["name"]
                    except Exception:
                        pass

                lsp_servers.append(
                    {
                        "name": display_name,
                        "package_name": package_name,
                        "path": str(item),
                    }
                )

    lsp_servers.sort(key=lambda x: x["name"].lower())

    return lsp_servers


def detect_keybinds():
    print("\nAttempting to detect keybinds from Neovim (currently non-functional)...")

    lua_script = """
    local keymaps = {}
    local modes = {'n', 'v', 'i', 'x', 't', 'o', 's'}

    for _, mode in ipairs(modes) do
        local mode_maps = vim.api.nvim_get_keymap(mode)
        for _, map in ipairs(mode_maps) do
            local lhs = map.lhs
            local rhs = map.rhs or ''
            local desc = map.desc or ''

            if not lhs:match('^<Plug>') and not lhs:match('^<SNR>') then
                if desc ~= '' or lhs:match('<[Ll]eader>') or lhs:match('^,') or lhs:match('^ ') then
                    table.insert(keymaps, {
                        mode = mode,
                        lhs = lhs,
                        rhs = desc ~= '' and desc or rhs:sub(1, 50),
                        desc = desc
                    })
                end
            end
        end
    end

    print(vim.json.encode(keymaps))
    vim.cmd('qa!')
    """

    temp_script_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".lua", delete=False, encoding="utf-8"
        ) as fp:
            fp.write(lua_script)
            temp_script_path = fp.name

        command = [
            "nvim",
            "--headless",
            "-c",
            f"autocmd VimEnter * luafile {temp_script_path}",
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=10,
        )

        if result.stdout:
            keymaps_data = json.loads(result.stdout.strip())
            keybinds = []

            for km in keymaps_data:
                keybinds.append(
                    {
                        "mode": km["mode"],
                        "key": km["lhs"],
                        "action": km["desc"] if km["desc"] else km["rhs"],
                    }
                )

            return keybinds

    except subprocess.TimeoutExpired:
        print("Warning: Neovim command timed out. This can happen with many plugins.")
    except FileNotFoundError:
        print("Warning: Neovim not found in PATH")
    except json.JSONDecodeError as e:
        print(f"Warning: Failed to parse keymaps from Neovim output: {e}")
    except Exception as e:
        print(f"Warning: An unexpected error occurred while detecting keybinds: {e}")
    finally:
        if temp_script_path and os.path.exists(temp_script_path):
            os.remove(temp_script_path)

    return []


def edit_plugins(detected_plugins):
    print(f"\nDetected {len(detected_plugins)} plugins from lazy.nvim")

    if not detected_plugins:
        return collect_plugins_manually()

    action = questionary.select(
        "What would you like to do?",
        choices=[
            "Use detected plugins as-is",
            "Edit descriptions for detected plugins",
            "Add plugins manually",
            "Skip plugins section",
        ],
    ).ask()

    if action == "Skip plugins section":
        return []
    elif action == "Add plugins manually":
        return collect_plugins_manually()
    elif action == "Use detected plugins as-is":
        return detected_plugins
    else:
        edited_plugins = []
        print("\nEdit plugin descriptions (press Enter to keep current description)")

        for plugin in detected_plugins:
            print(f"\n--- {plugin['name']} ---")
            if plugin["description"]:
                print(f"Current: {plugin['description']}")

            new_desc = questionary.text(
                "New description (or Enter to keep):", default=plugin["description"]
            ).ask()

            edited_plugins.append({"name": plugin["name"], "description": new_desc})

        return edited_plugins


def edit_keybinds(detected_keybinds):
    print(f"\nDetected {len(detected_keybinds)} keybinds from Neovim")

    if not detected_keybinds:
        add_manual = questionary.confirm(
            "No keybinds detected. Add manually?", default=True
        ).ask()
        return collect_keybinds_manually() if add_manual else []

    action = questionary.select(
        "What would you like to do with detected keybinds?",
        choices=[
            "Use detected keybinds as-is",
            "Filter and edit keybinds",
            "Add keybinds manually",
            "Skip keybinds section",
        ],
    ).ask()

    if action == "Skip keybinds section":
        return []
    elif action == "Add keybinds manually":
        return collect_keybinds_manually()
    elif action == "Use detected keybinds as-is":
        return detected_keybinds
    else:
        print("\nSelect which keybinds to include:")
        selected_keybinds = []

        for kb in detected_keybinds:
            include = questionary.confirm(
                f"Include [{kb['mode']}] {kb['key']} -> {kb['action'][:50]}?",
                default=True,
            ).ask()

            if include:
                selected_keybinds.append(kb)

        return selected_keybinds


def edit_lsp_servers(detected_servers):
    print(f"\nDetected {len(detected_servers)} LSP servers from Mason")

    if not detected_servers:
        add_manual = questionary.confirm(
            "No LSP servers detected. Add manually?", default=True
        ).ask()
        return collect_lsp_servers_manually() if add_manual else []

    action = questionary.select(
        "What would you like to do with detected LSP servers?",
        choices=[
            "Use detected servers as-is",
            "Select which servers to include",
            "Add servers manually",
            "Skip LSP section",
        ],
    ).ask()

    if action == "Skip LSP section":
        return []
    elif action == "Add servers manually":
        return collect_lsp_servers_manually()
    elif action == "Use detected servers as-is":
        return [s["name"] for s in detected_servers]
    else:
        print("\nSelect which LSP servers to include:")
        selected_servers = []

        for server in detected_servers:
            include = questionary.confirm(
                f"Include {server['name']}?", default=True
            ).ask()

            if include:
                selected_servers.append(server["name"])

        return selected_servers


def collect_plugins_manually():
    plugins = []
    print("\nAdd plugins manually (press Enter with empty name when done)")

    while True:
        name = questionary.text(
            "Plugin name (e.g., 'nvim-telescope/telescope.nvim'):", default=""
        ).ask()

        if not name:
            break

        description = questionary.text(f"Description for {name}:", default="").ask()

        plugins.append({"name": name, "description": description})

    return plugins


def collect_keybinds_manually():
    keybinds = []
    print("\nAdd keybinds manually (press Enter with empty key when done)")

    while True:
        key = questionary.text("Keybind (e.g., '<leader>ff'):", default="").ask()

        if not key:
            break

        action = questionary.text(f"Action for {key}:", default="").ask()

        mode = questionary.text(
            f"Mode for {key} (e.g., 'n', 'v', 'i'):", default="n"
        ).ask()

        keybinds.append({"key": key, "action": action, "mode": mode})

    return keybinds


def collect_vim_options():
    options = []
    print("\nLet's add your vim options (press Enter with empty option when done)")

    while True:
        option = questionary.text(
            "Option (e.g., 'number', 'relativenumber'):", default=""
        ).ask()

        if not option:
            break

        value = questionary.text(
            f"Value for {option} (leave empty for boolean true):", default=""
        ).ask()

        options.append({"option": option, "value": value if value else "true"})

    return options


def collect_lsp_servers_manually():
    servers = []
    print("\nAdd LSP servers manually (press Enter with empty name when done)")

    while True:
        server = questionary.text(
            "LSP server (e.g., 'lua_ls', 'pyright'):", default=""
        ).ask()

        if not server:
            break

        servers.append(server)

    return servers


def generate_readme(
    config_name,
    description,
    colorscheme,
    plugins,
    keybinds,
    vim_options,
    lsp_servers,
    additional_notes,
):
    content = f"""# {config_name}

{description}

**Last Updated:** {datetime.now().strftime('%Y-%m-%d')}

## Table of Contents

- [Colorscheme](#colorscheme)
- [Features](#features)
- [Plugins](#plugins)
- [Key Bindings](#key-bindings)
- [Vim Options](#vim-options)
- [LSP Configuration](#lsp-configuration)
- [Installation](#installation)
- [Additional Notes](#additional-notes)

---

## Colorscheme

**{colorscheme}**

---

## Plugins

<details open>
<summary>Installed Plugins ({len(plugins)} total)</summary>

"""

    if plugins:
        for plugin in plugins:
            plugin_name = plugin["name"]
            if (
                "/" in plugin_name
                and not " " in plugin_name
                and plugin_name.count("/") == 1
            ):
                plugin_display = f"[{plugin_name}](https://github.com/{plugin_name})"
            else:
                plugin_display = plugin_name

            content += f"### {plugin_display}\n\n"
            if plugin["description"]:
                content += f"{plugin['description']}\n\n"
    else:
        content += "*No plugins listed*\n\n"

    content += "</details>\n\n---\n\n## Key Bindings\n\n"
    content += "<details>\n<summary>View all keybindings</summary>\n\n"

    if keybinds:
        content += "| Mode | Keybind | Action |\n"
        content += "|------|---------|--------|\n"
        for keybind in keybinds:
            mode = keybind.get("mode", "n")
            content += f"| `{mode}` | `{keybind['key']}` | {keybind['action']} |\n"
    else:
        content += "*No custom keybinds listed*\n\n"

    content += "\n</details>\n\n---\n\n## Vim Options\n\n"
    content += "<details>\n<summary>View vim options</summary>\n\n"

    if vim_options:
        content += "```lua\n"
        for opt in vim_options:
            if opt["value"] == "true":
                content += f"vim.opt.{opt['option']} = true\n"
            else:
                content += f"vim.opt.{opt['option']} = {opt['value']}\n"
        content += "```\n\n"
    else:
        content += "*No vim options listed*\n\n"

    content += "</details>\n\n---\n\n## LSP Configuration\n\n"
    content += "<details>\n<summary>Configured LSP servers</summary>\n\n"

    if lsp_servers:
        for server in lsp_servers:
            content += f"- `{server}`\n"
        content += "\n"
    else:
        content += "*No LSP servers configured*\n\n"

    content += "</details>\n\n---\n\n## Installation\n\n"
    content += "<details>\n<summary>Installation steps</summary>\n\n"
    content += """### Prerequisites

- Neovim >= 0.9.0
- Git
- A Nerd Font (optional, for icons)
- ripgrep (for telescope grep)

### Steps

1. **Backup your existing configuration**
   ```bash
   mv ~/.config/nvim ~/.config/nvim.backup
   ```

2. **Clone this repository**
   ```bash
   git clone <your-repo-url> ~/.config/nvim
   ```

3. **Open Neovim**
   ```bash
   nvim
   ```

4. **Install plugins**
   - Lazy.nvim should automatically install plugins on first launch
   - Or run `:Lazy sync` to manually sync plugins

5. **Install LSP servers**
   - Run `:Mason` to open the Mason UI
   - Install the required LSP servers listed above

6. **Restart Neovim**

</details>

---

(Generated using [nvimmdgen](https://github.com/TheBearodactyl/nvimmdgen))
"""

    if additional_notes:
        content += f"## Additional Notes\n\n{additional_notes}\n\n---\n\n"

    return content


def main():
    nvim_data_path = get_nvim_data_path()
    lazy_path = get_lazy_data_path()
    mason_path = get_mason_path()

    print(f"Neovim data path: {nvim_data_path}")
    print(f"Lazy.nvim path: {lazy_path}")
    print(f"Mason path: {mason_path}")

    config_name = questionary.text(
        "What's your Neovim config name?", default="My Neovim Config"
    ).ask()

    description = questionary.text(
        "Describe your config (one line):",
        default="A blazingly fast Neovim configuration",
    ).ask()

    colorscheme = questionary.text(
        "What colorscheme do you use?", default="catppuccin"
    ).ask()

    print("\nDetecting installed plugins...")

    detected_plugins = detect_installed_plugins()
    plugins = edit_plugins(detected_plugins)
    detected_keybinds = detect_keybinds()
    keybinds = edit_keybinds(detected_keybinds)
    add_options = questionary.confirm("Add vim options?", default=True).ask()
    vim_options = collect_vim_options() if add_options else []

    print("\nDetecting LSP servers from Mason...")
    detected_lsp = detect_mason_lsp_servers()
    lsp_servers = edit_lsp_servers(detected_lsp)

    additional_notes = questionary.text(
        "Any additional notes? (optional):", default=""
    ).ask()

    readme_content = generate_readme(
        config_name,
        description,
        colorscheme,
        plugins,
        keybinds,
        vim_options,
        lsp_servers,
        additional_notes,
    )

    output_choice = questionary.select(
        "Where would you like to save the README?",
        choices=["Current directory (README.md)", "Print to console", "Custom path"],
    ).ask()

    if output_choice == "Print to console":
        print("\n" + "=" * 60)
        print(readme_content)
        print("=" * 60)
    elif output_choice == "Current directory (README.md)":
        Path("README.md").write_text(readme_content)
        print("Success! README.md saved to current directory!")
    else:
        custom_path = questionary.path("Enter the full path:").ask()
        Path(custom_path).write_text(readme_content)
        print(f"Success! README.md saved to {custom_path}!")


if __name__ == "__main__":
    main()
