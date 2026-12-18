from importlib.resources import files


def load_sql(directory: str, name: str) -> str:
    """The text of `sql/<directory>/<name>.sql`, packaged with the project."""
    return files("civic_service_requests").joinpath("sql", directory, f"{name}.sql").read_text()
