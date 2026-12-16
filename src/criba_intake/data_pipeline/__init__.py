"""Canalización local de datos de FS8.

Este módulo no importa DuckDB: la API y el resto de Criba pueden arrancar sin
cargar su extensión nativa.
"""

from criba_intake.data_pipeline.rules import evaluate_records

__all__ = ["evaluate_records"]
