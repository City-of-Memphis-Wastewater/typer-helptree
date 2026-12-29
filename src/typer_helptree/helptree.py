#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# src/typer_helptree/helpers.py
from __future__ import annotations

import logging
from enum import Enum
from typing import Any, Dict, Optional, TypeGuard

import click
from rich.tree import Tree

# if not logging.getLogger().handlers:
#    logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)
# logger.setLevel(logging.DEBUG)


def _get_param_data(param: click.Parameter) -> Dict[str, Any]:
    """Extract parameter metadata using Click's public interfaces."""

    default_val = param.default

    if isinstance(default_val, Enum):
        default_val = default_val.value
    elif default_val is not None and not isinstance(
        default_val, (str, int, float, bool, list, dict)
    ):
        if type(default_val).__name__ == "Sentinel":
            default_val = None
        else:
            default_val = str(default_val)

    return {
        "name": param.name,
        "opts": getattr(param, "opts", []),
        "secondary_opts": getattr(param, "secondary_opts", []),
        "type": str(param.type),
        "required": param.required,
        "default": default_val,
        "help": getattr(param, "help", "") or "",
        "hidden": getattr(param, "hidden", False),
        "is_flag": getattr(param, "is_flag", False),
        "envvar": param.envvar,
    }


def _format_param_label(param: click.Parameter) -> str:
    """Format a Click parameter for display in a Rich tree."""
    if isinstance(param, click.Option):
        flag_names = " / ".join(param.opts)
        default_value = param.default

        default_str = ""
        if default_value is not None:
            default_str = f" [dim](default: {default_value})[/dim]"

        help_text = param.help or ""

        return f"[green]{flag_names}[/green]: " f"[dim]{help_text}[/dim]{default_str}"

    if isinstance(param, click.Argument):
        arg_name = (param.name or "argument").upper()
        return f"[magenta]ARG: {arg_name}[/magenta]"

    return f"[magenta]{param.name or 'PARAMETER'}[/magenta]"


def _add_parameters_to_node(click_command: click.Command, tree_node: Tree) -> None:
    """Extracts parameters and appends them to the Rich tree node."""
    if not hasattr(click_command, "params") or not click_command.params:
        return

    visible_params = [
        p
        for p in click_command.params
        if not (hasattr(p, "opts") and any(opt in ("-h", "--help") for opt in p.opts))
    ]

    if visible_params:
        params_branch = tree_node.add("[yellow]Parameters[/yellow]")
        for param in visible_params:
            params_branch.add(_format_param_label(param))


def build_help_tree(click_command: click.Command, tree_node: Tree, ctx: click.Context) -> None:
    """Builds the Rich Tree structure recursively."""
    _add_parameters_to_node(click_command, tree_node)

    logger.debug(
        "ENTER build_help_tree: command=%s type=%s ctx=%s",
        click_command.name,
        type(click_command).__name__,
        hex(id(ctx)),
    )

    logger.debug(
        "class=%r is_group()=%s mro=%s",
        type(click_command),
        is_group(click_command),
        type(click_command).__mro__,
    )

    print("COMMAND:", type(click_command))
    print("MODULE:", type(click_command).__module__)
    print("IS GROUP:", is_group(click_command))
    print("HAS LIST:", hasattr(click_command, "list_commands"))
    print("HAS GET:", hasattr(click_command, "get_command"))

    if is_group(click_command):
        command_names = []
        group_names = []

        # local_ctx = click.Context(click_command)
        local_ctx = make_context(click_command, ctx)

        logger.debug(
            "helptree: %s commands=%s",
            click_command.name,
            click_command.list_commands(local_ctx),
        )

        for cmd_name in click_command.list_commands(local_ctx):
            logger.debug(
                "Resolving child: parent=%s child=%s",
                click_command.name,
                cmd_name,
            )

            cmd = click_command.get_command(local_ctx, cmd_name)

            if cmd is None:
                # logger.warning(
                #    "helptree: get_command(%s) returned None under %s",
                #    cmd_name,
                #    click_command.name,
                # )
                continue

            if cmd.name == "helptree":
                logger.debug("helptree: skipping internal helptree command")
                continue
            # ---
            if is_group(cmd):
                group_names.append(cmd_name)
            else:
                command_names.append(cmd_name)

        # Sort for stability
        command_names.sort()
        group_names.sort()

        # Render commands first
        for cmd_name in command_names:
            cmd = click_command.get_command(local_ctx, cmd_name)
            if cmd is None:
                continue
            raw_help = cmd.help or ""
            full_description = (
                raw_help.splitlines()[0].strip() if raw_help else "No description available."
            )

            sub_node = tree_node.add(
                f"[bold white]{cmd_name}[/bold white] - [dim]{full_description}[/dim]"
            )
            # md_ctx = click.Context(cmd)
            cmd_ctx = make_context(cmd, local_ctx)

            build_help_tree(cmd, sub_node, cmd_ctx)

        # Render sub-apps second
        for cmd_name in group_names:
            cmd = click_command.get_command(local_ctx, cmd_name)
            if cmd is None:
                continue
            raw_help = cmd.help or ""
            full_description = (
                raw_help.splitlines()[0].strip() if raw_help else "No description available."
            )

            sub_node = tree_node.add(
                (
                    f"[bold cyan]{cmd_name}[/bold cyan] "
                    f"[dim](app)[/dim] - [dim]{full_description}[/dim]"
                )
            )
            # cmd_ctx = click.Context(cmd)
            cmd_ctx = make_context(cmd, local_ctx)

            build_help_tree(cmd, sub_node, cmd_ctx)

        logger.debug(
            "Contexts: parent_ctx=%s local_ctx=%s",
            hex(id(ctx)),
            hex(id(local_ctx)),
        )
    logger.debug(
        "EXIT build_help_tree: command=%s",
        click_command.name,
    )


def build_help_data(
    click_command: click.Command,
    ctx: click.Context,
    version: Optional[str] = None,
) -> Dict[str, Any]:
    """Recursively builds a dictionary for JSON export, utilizing _get_param_data."""

    is_group_cmd = is_group(click_command)

    node_data = {
        "name": click_command.name or "app",
        "help": (getattr(click_command, "help", None) or click_command.get_short_help_str() or ""),
        "kind": "app" if is_group_cmd else "command",
        "is_group": is_group_cmd,  # kept for compatibility
        "parameters": [],
        "subcommands": [],
    }

    # Only add version to the root node
    if version:
        node_data["version"] = version

    if hasattr(click_command, "params"):
        for param in click_command.params:
            if hasattr(param, "opts") and any(opt in ("-h", "--help") for opt in param.opts):
                continue
            # Skip internal helptree flags # MAINTENANCE BURDEN
            if param.name in ["export_json", "export_txt"]:
                continue
            # Logic restored: uses the helper function
            node_data["parameters"].append(_get_param_data(param))

    if is_group(click_command):
        command_names: list[str] = []
        group_names: list[str] = []

        command_names_raw = click_command.list_commands(ctx)

        logger.debug(
            "helptree: command=%s list_commands=%s",
            click_command.name,
            command_names_raw,
        )
        for cmd_name in command_names_raw:

            cmd = click_command.get_command(ctx, cmd_name)
            # ---
            # if not cmd or cmd.name == "helptree":
            #    continue

            if cmd is None:
                logger.warning(
                    "helptree: get_command(%s) returned None under %s",
                    cmd_name,
                    click_command.name,
                )
                continue

            if cmd.name == "helptree":
                logger.debug("helptree: skipping internal helptree command")
                continue
            # ---
            if is_group(cmd):
                group_names.append(cmd_name)
            else:
                command_names.append(cmd_name)

        # Stable ordering
        command_names.sort()
        group_names.sort()

        for cmd_name in command_names:
            cmd = click_command.get_command(ctx, cmd_name)
            if cmd is None:
                continue

            child_ctx = make_context(cmd, ctx)
            node_data["subcommands"].append(build_help_data(cmd, child_ctx))

        for cmd_name in group_names:
            cmd = click_command.get_command(ctx, cmd_name)
            if cmd is None:
                continue

            child_ctx = make_context(cmd, ctx)
            node_data["subcommands"].append(build_help_data(cmd, child_ctx))

    return node_data

def is_group(cmd: Any) -> bool:
    """Return whether a command supports child commands."""
    return callable(getattr(cmd, "list_commands", None)) and callable(
        getattr(cmd, "get_command", None)
    )
#def is_group(cmd: click.Command) -> TypeGuard[click.Group]:
#    """Return whether a Click command supports child commands."""
#    return isinstance(cmd, click.Group)


def make_context(
    cmd: click.Command,
    parent: click.Context | None = None,
) -> click.Context:
    """Create a Click context for a command."""
    return click.Context(cmd, parent=parent)
