"""Działy, do których agent może przekazać wiadomość. Jedyne źródło listy adresów."""

from enum import StrEnum


class Department(StrEnum):
    HUMAN_RESOURCES = "human-resources@example.com"
    HELP_DESK = "help-desk@example.com"
    IT = "it@example.com"
    KADRY = "kadry@example.com"
    OTHER = "other@example.com"  # fallback dla nierozpoznanych zgłoszeń
