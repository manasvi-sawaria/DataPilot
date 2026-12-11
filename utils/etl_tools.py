import ipaddress
import os
import re
import socket
import subprocess
import uuid
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
import pandas as pd

from config import settings

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# The only places output files may go (the second one is for eval v2)
OUTPUT_ROOTS = (PROJECT_ROOT / "data", PROJECT_ROOT / "evals" / "v2" / "etl_out")
# The only places input files may come from
INPUT_ROOTS = (PROJECT_ROOT / "data", PROJECT_ROOT / "evals" / "v2")
FORMATS = ("csv", "json", "parquet")
REQUEST_TIMEOUT = 10  # seconds
MAX_REDIRECTS = 5
SANDBOX_IMAGE = "etl-sandbox"  # built from sandbox/Dockerfile
SANDBOX_TIMEOUT = 30  # seconds
SANDBOX_OUTPUT = "/sandbox/output"  # where the output folder appears inside the container


ETL_DISABLED_REPLY = ("ETL is disabled in this live demo because it needs a Docker sandbox. "
                      "Run the project locally to use it.")


def etl_available() -> bool:
    """ETL runs only when it is enabled and the Docker sandbox can be used. There is no exec() fallback."""
    if not settings.etl_enabled:
        return False
    try:
        result = subprocess.run(["docker", "image", "inspect", SANDBOX_IMAGE],
                                capture_output=True, timeout=10)
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return False  # no Docker on PATH (e.g. on Render), or the daemon isn't answering
    return result.returncode == 0  # fails if the daemon is down or the image isn't built


def sandbox_input_path(input_file_path: str) -> str:
    """Where the input file appears inside the container."""
    return f"/sandbox/input/{Path(input_file_path).name}"


def resolve_output_folder(output_folder: str) -> Path:
    """Absolute path of the folder, or ValueError if it is outside the allowed ones."""
    # Relative paths start at the project root; resolve() also collapses any ".."
    folder = (PROJECT_ROOT / output_folder).resolve()
    if not any(folder.is_relative_to(root) for root in OUTPUT_ROOTS):
        raise ValueError(f"Output folder must be inside data/ or evals/v2/etl_out/, not {output_folder}")
    return folder


def resolve_input_file(input_file_path: str) -> Path:
    """Absolute path of the data file, or ValueError if it isn't one we may read."""
    file = (PROJECT_ROOT / input_file_path).resolve()
    if not any(file.is_relative_to(root) for root in INPUT_ROOTS):
        raise ValueError(f"Input file must be inside data/ or evals/v2/, not {input_file_path}")
    if not file.is_file() or file.suffix.lower().lstrip(".") not in FORMATS:
        raise ValueError(f"Input must be an existing csv, json or parquet file: {input_file_path}")
    return file


# Success messages of the two ETL tools; the captured part is the saved file's path
_SAVED_PATTERNS = (
    re.compile(r"Data successfully extracted and saved to (.+)$", re.MULTILINE),
    re.compile(r"The data is transformed and saved at (.+?) in \S+ format"),
)


def saved_file_from_tool_message(text: str) -> str:
    """Path of the file an ETL tool saved, relative to the project root, or "" if none was saved."""
    for pattern in _SAVED_PATTERNS:
        match = pattern.search(text)
        if match:
            file = Path(match.group(1).strip()).resolve()
            if file.is_file() and file.is_relative_to(PROJECT_ROOT):
                return file.relative_to(PROJECT_ROOT).as_posix()
    return ""


def resolve_download_file(path: str) -> Path:
    """Absolute path of a file the website may download, or ValueError.

    Only data files (csv, json, parquet) inside data/ are allowed, so a request like
    "../.env" can never reach the API keys or anything else on the computer.
    """
    file = (PROJECT_ROOT / path).resolve()  # resolve() collapses any ".."
    if not file.is_relative_to(PROJECT_ROOT / "data"):
        raise ValueError("Only files inside data/ can be downloaded")
    if file.suffix.lower().lstrip(".") not in FORMATS or not file.is_file():
        raise ValueError("No such csv, json or parquet file")
    return file


def check_url(url: str) -> None:
    """ValueError unless the URL is http(s) and its host has only public IP addresses."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"Only http and https URLs are allowed: {url}")
    try:
        addresses = socket.getaddrinfo(parts.hostname, None)
    except socket.gaierror as e:
        raise ValueError(f"Could not resolve {parts.hostname}: {e}")
    for address in addresses:
        ip = ipaddress.ip_address(address[4][0].split("%")[0])
        if not ip.is_global or ip.is_multicast:
            raise ValueError(f"URL points to a local or private address: {parts.hostname} ({ip})")


def fetch(url: str) -> requests.Response:
    """GET with a timeout, checking the URL and every redirect it leads to."""
    for _ in range(MAX_REDIRECTS + 1):
        check_url(url)
        response = requests.get(url, timeout=REQUEST_TIMEOUT, allow_redirects=False)
        if not response.is_redirect:
            return response
        url = urljoin(url, response.headers["location"])
    raise ValueError("Too many redirects")

class ETLTools:

    def __init__(self):
        pass

    def extract_load(self,url:str, output_folder:str, format:str):
        """
        This tool extracts the data from the API (url) and loads it into the
        the desired location (output_folder).

        Args:
            url (str): The API endpoint from which to extract data.
            output_folder (str): The folder where the extracted data will be saved.
        
        Returns:
            str: A message indicating the success or failure of the operation.

        """

        try:
            output_folder = resolve_output_folder(output_folder)
            if format not in FORMATS:
                return f"Unsupported format: {format}"

            response = fetch(url)
            response.raise_for_status()
            data  = response.json()

            filename = os.path.join(output_folder, f"extracted_data.{format}")
            os.makedirs(output_folder, exist_ok=True)

            df = pd.json_normalize(data['results'])
            if format == "csv":
                df.to_csv(filename, index=False)
            elif format == "json":
                df.to_json(filename, orient="records", lines=True)
            else:
                df.to_parquet(filename, index=False)

            return f"Data successfully extracted and saved to {filename}"
        except (requests.exceptions.RequestException, ValueError) as e:
            return f"Failed to extract data: {e}"


    def transform_load_context(self, file_path:str):
        """
        This tool transforms the data from the specified file and loads it into the
        desired location (output_folder).

        Args:
            file_path (str): The path to the file containing the data to be transformed.
            output_folder (str): The folder where the transformed data will be saved.
            output_format (str): The format in which to save the transformed data (csv, json, parquet).
        Returns:
            str: A message indicating the success or failure of the operation.
        """

        file_extension = os.path.splitext(file_path)[1].lower()
        if file_extension == ".csv":
            df = pd.read_csv(file_path)
        elif file_extension == ".json":
            df = pd.read_json(file_path, lines=True)
        elif file_extension == ".parquet":
            df = pd.read_parquet(file_path)
        else:
            return f"Unsupported file format: {file_extension}"

        top_3_rows = str(df.head(3))

        return top_3_rows


    def execute_code(self, code: str, input_file_path: str, output_folder: str):
        """
        Runs the code in a throwaway Docker container with no network, 512 MB of memory
        and a time limit. It can only see the input file (read-only) and the output folder.

        Args:
            code (str): Python code that uses the container paths.
            input_file_path (str): Host path of the file to mount.
            output_folder (str): Host path of the folder to mount, already checked.
        Returns:
            str: "Code executed successfully." or an error message.
        """
        if not etl_available():
            return f"Failed to execute code: {ETL_DISABLED_REPLY}"

        try:
            input_file = resolve_input_file(input_file_path)
        except ValueError as e:
            return f"Failed to execute code: {e}"
        os.makedirs(output_folder, exist_ok=True)

        name = f"etl-{uuid.uuid4().hex}"
        command = [
            "docker", "run", "--rm", "-i", "--name", name,
            "--pull", "never",
            "--network", "none",
            "--memory", "512m", "--memory-swap", "512m",
            "--cpus", "1", "--pids-limit", "100",
            "--read-only", "--tmpfs", "/tmp",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--mount", f"type=bind,source={input_file},target={sandbox_input_path(input_file_path)},readonly",
            "--mount", f"type=bind,source={output_folder},target={SANDBOX_OUTPUT}",
        ]
        if hasattr(os, "getuid"):  # Linux/macOS: write files as the current user
            command += ["--user", f"{os.getuid()}:{os.getgid()}"]
        command += [SANDBOX_IMAGE, "python", "-"]

        try:
            result = subprocess.run(command, input=code, capture_output=True, text=True,
                                    encoding="utf-8", errors="replace", timeout=SANDBOX_TIMEOUT)
        except subprocess.TimeoutExpired:
            # Stopping the docker command doesn't stop the container, so kill it by name
            subprocess.run(["docker", "kill", name], capture_output=True)
            return f"Failed to execute code: it ran longer than {SANDBOX_TIMEOUT} seconds"
        except FileNotFoundError:
            return "Failed to execute code: Docker is not installed or not on PATH"

        if result.returncode == 0:
            return "Code executed successfully."
        if result.returncode == 137:
            return "Failed to execute code: the container was killed, most likely over the 512 MB memory limit"
        # The last line of a traceback is the actual error, so lead with it
        stderr = result.stderr.strip()
        error = stderr.splitlines()[-1] if stderr else f"exit code {result.returncode}"
        return f"Failed to execute code: {error}\n{stderr[-2000:]}"


if __name__ == "__main__":
    obj = ETLTools()
    path = "C:\\Data_Agent\\data\\extract\\extracted_data.csv"
    print(obj.transform_load_context(path))
          