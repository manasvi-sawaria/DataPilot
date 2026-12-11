import ipaddress
import os
import socket
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# The only places output files may go (the second one is for eval v2)
OUTPUT_ROOTS = (PROJECT_ROOT / "data", PROJECT_ROOT / "evals" / "v2" / "etl_out")
FORMATS = ("csv", "json", "parquet")
REQUEST_TIMEOUT = 10  # seconds
MAX_REDIRECTS = 5


def resolve_output_folder(output_folder: str) -> Path:
    """Absolute path of the folder, or ValueError if it is outside the allowed ones."""
    # Relative paths start at the project root; resolve() also collapses any ".."
    folder = (PROJECT_ROOT / output_folder).resolve()
    if not any(folder.is_relative_to(root) for root in OUTPUT_ROOTS):
        raise ValueError(f"Output folder must be inside data/ or evals/v2/etl_out/, not {output_folder}")
    return folder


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


    def execute_code(self,code:str):
        """
        This tool executes the provided code and returns the output.

        Args:
            code (str): The code to be executed.
        Returns:
            str: The output of the executed code or an error message if execution fails.
        """

        try:
            exec(code)
            return "Code executed successfully."
        except Exception as e:
            return f"Failed to execute code: {e}"


if __name__ == "__main__":
    obj = ETLTools()
    path = "C:\\Data_Agent\\data\\extract\\extracted_data.csv"
    print(obj.transform_load_context(path))
          