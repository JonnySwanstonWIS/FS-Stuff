import csv
import re
import xlsxwriter
import os
import shutil
import json
import requests
import time
import base64
import logging
import config
# Get the root logger or module logger
logger = logging.getLogger() # or logger = logging.getLogger()

def get_group_id_by_name(groups,group_name):
    for group in groups:
        if hasattr(group, 'name') and group.name == group_name:
            return group.id
    return None  # Return None if no group with the given name is found

def save_to_file(data, filename, folderpath="cache"):
    """Save data to a JSON file in the specified folder (default is 'cache')."""
    # Ensure the folder exists
    if not os.path.exists(folderpath):
        os.makedirs(folderpath)
    
    # Create the full file path
    filepath = os.path.join(folderpath, filename)
    
    # Save the data to the file
    with open(filepath, 'w') as f:
        json.dump(data, f, indent=4)

    logger.debug(f"Data saved to {filepath}")

def build_query_string(params):
    """Build a query string from a dictionary of parameters."""
    return '&'.join(f"{key}={value}" for key, value in params.items())

def fetch_data(endpoint, payload=None, params=None, writefile=False, filename=None, limited=False, pagination=True, secondary=None):
    """Fetch data from Freshservice and optionally save to a file."""
    method = 'GET'
    data = []
    page = 1
    resultcount = 100
    if params and "query" in params and endpoint=="tickets":
        endpoint += "/filter"

    # Create a session
    with requests.Session() as session:
        while resultcount == 100 and (not limited or (limited and page < 5)):
            query_string = build_query_string(params) if params else ''
            if pagination:
                full_endpoint = f"{endpoint}?page={page}&per_page=100&{query_string}"
                response = make_request_fs( method, full_endpoint, payload,session=session,secondary=secondary)
                items = response.get(endpoint.split('/')[0], [])

                items = response.get(endpoint.split('/')[0], [])
                if items == []:
                    items = response.get(endpoint.split('/')[0][:-1], [])  # Remove the "s"
                if items == [] and endpoint.split('/')[0] == "jobs":
                    items = response.get("relationships", [])  # check for relationship jobs
                if items == [] and endpoint.split('/')[0] == "service_catalog" and endpoint.split('/')[-1] == 'categories':
                    items = response.get("service_categories", [])  # check for relationship jobs
                if items == [] and endpoint.split('/')[0] == "service_catalog" and endpoint.split('/')[-1] == 'items':
                    items = response.get("service_items", [])  # check for relationship jobs
                if items == [] and endpoint.split('/')[0] == "service_catalog":
                    items = response.get("service_item", [])  # check for relationship jobs
                    
                data = items
                resultcount = len(items)


                logger.debug(f"{page} page of {endpoint}")
                page += 1
            else:
                full_endpoint = f"{endpoint}?{query_string}"
                response = make_request_fs(method, full_endpoint, payload,session=session,secondary=secondary)
                items = response.get(endpoint.split('/')[0], [])
                if items == []:
                    items = response.get(endpoint.split('/')[0][:-1], [])  # Remove the "s"
                if items == [] and endpoint.split('/')[0] == "jobs":
                    items = response.get("relationships", [])  # check for relationship jobs
                if items == [] and endpoint.split('/')[0] == "service_catalog" and endpoint.split('/')[-1] == 'categories':
                    items = response.get("service_categories", [])  # check for relationship jobs
                if items == [] and endpoint.split('/')[0] == "service_catalog" and endpoint.split('/')[-1] == 'items':
                    items = response.get("service_items", [])  # check for relationship jobs
                    
                data = items
                resultcount = 1
                
    if writefile and filename:
        save_to_file(data, filename)

    return data

def load_settings(args=None,secondary=None):
    """Load settings from a JSON file."""
    if(args):
        with open(args.config) as f:
            return json.load(f)
    with open('settings.json') as f:
        settings = json.load(f)
    if secondary:
        return settings["secondaryFS"]
    return settings
        
        
def make_request_fs( method, endpoint, payload=None, files=None,session=None,headers=None,secondary=None):
    """Make a request to the Freshservice API."""
    
    if session is None and method != "Delete":
        session = requests.Session()
    is_note = endpoint.endswith("/notes")
    settings = load_settings(secondary=secondary)

    USERNAME = settings['apikey']
    PASSWORD = settings.get('password', '')
    DomainURL = settings['URL']
    if endpoint.startswith("https"):
        URL = endpoint
    else:
        URL = f"{DomainURL}{endpoint}"

    auth_header = base64.b64encode(f"{USERNAME}:{PASSWORD}".encode('utf-8')).decode('utf-8')
    if headers:
        headers.update({"Authorization": f"Basic {auth_header}"})
    else:
        headers = {
            "Authorization": f"Basic {auth_header}"
        }
        if not files:
            headers.update({"Content-Type": "application/json"})
        
    try:
        if method=='DELETE':
            response = requests.request(method, URL, headers=headers, files=files, json=payload)
            remain = response.headers.get('X-Ratelimit-Remaining', 1)
            logger.info(f"{method} - {remain} remaining - {endpoint}")
            
            if int(remain) < 10:
                time.sleep(2)
            
            if int(remain) < 5:
                time.sleep(5)
            if response.status_code == 429:
                retry_after = int(response.headers.get('Retry-After', 1))
                logger.info(f"Rate limit exceeded. Retrying after {retry_after} seconds...")
                time.sleep(retry_after)
                return make_request_fs(method, endpoint, payload, files,session=session)
            
            if response.status_code == 405 and "DELETE method is not allowed. It should be one of these method(s):" in response.text:
                logger.info(f"Delete failed, ticket already deleted {endpoint}")
                return True
            if response.status_code == 204:
                return True
        if files and is_note:
            # If files are present, send the request with files and data (payload as form data)
            response = session.request(method, URL, headers=headers, files=files, data=payload)
            logger.info(f"{method} - {response.headers.get('X-Ratelimit-Remaining', 1)} remaining - {endpoint}")
        elif files and not is_note:
            # If files are present, send the request with files and data (payload as form data)
            response = session.request(method, URL, headers=headers, files=files, json=payload)
            logger.info(f"{method} - {response.headers.get('X-Ratelimit-Remaining', 1)} remaining - {endpoint}")

        else:
            # If no files, send the request with JSON
            response = session.request(method, URL, headers=headers, json=payload)
            remain = response.headers.get('X-Ratelimit-Remaining', 1)
            logger.info(f"{method} - {remain} remaining - {endpoint}")
            if int(remain) < 10:
                time.sleep(2)
            
            if int(remain) < 5:
                time.sleep(5)

        if response.status_code == 429:
            retry_after = int(response.headers.get('Retry-After', 1))
            logger.info(f"Rate limit exceeded. Retrying after {retry_after} seconds...")
            time.sleep(retry_after)
            return make_request_fs(method, endpoint, payload, files,session=session)
        if response.status_code == 400 and "Assigned agent isn't a member of the group." in response.text:
            logger.warning(f"Agent Assignment Failed {endpoint} {payload['responder_id']} - Retrying - Request failed with status {response.status_code}: {response.text}")
            payload.pop("responder_id", None)
            return make_request_fs(method, endpoint, payload, files,session=session)
        if response.status_code == 403 and "You are not authorized to perform this action on behalf of this user" in response.text:
            logger.warning(f"Update failed due to permissions {endpoint} Request failed with status {response.status_code}: {response.text}")
            return False
        if response.status_code == 405 and "DELETE method is not allowed. It should be one of these method(s):" in response.text:
            logger.info(f"Delete failed, ticket already deleted {endpoint}")
            return True
        if response.status_code == 204:
            return True
        
        if 200 <= response.status_code < 300:
            return response.json()
        else:
            logger.error(f"Request failed with status {response.status_code}: {response.text}")
            raise Exception(f"Request failed with status {response.status_code}: {response.text}")

    except requests.exceptions.RequestException as e:
        raise Exception(f"Error during request: {e}")

def file_exists(filename):
    """Check if a file exists in the 'cache' subfolder."""
    filepath = os.path.join('cache', filename)
    return os.path.isfile(filepath)

def load_from_file(filename, folderpath="cache"):
    """Load data from a JSON file in the specified folder (default is 'cache'). Returns an empty list if the file does not exist."""
    # Create the full file path
    filepath = os.path.join(folderpath, filename)
    
    # Check if the file exists
    if not os.path.exists(filepath):
        return []  # Return an empty list if the file does not exist

    # Load and return the data from the file
    with open(filepath, 'r') as f:
        return json.load(f)

def save_attachment_locally(new_attachment, bd_ticket_id,comment_id=None):
    """Save a BossDesk attachment locally, return the file path if successful."""
    secure_url = new_attachment.get("secure_url")
    attachment_id = new_attachment.get("id")
    original_file_name = new_attachment.get("name")
    
    # Extract the file extension and base name from the original file name
    base_name, file_extension = os.path.splitext(original_file_name)
    file_name = f'{base_name}_{attachment_id}{file_extension}'  # Create new file name
    
    if comment_id:
        folder_path = f'cache/tickets/{bd_ticket_id}/comments/{comment_id}/attachments'
    else:
        folder_path = f'cache/tickets/{bd_ticket_id}/attachments'
 
    file_path = os.path.join(folder_path, file_name)
    
    # Create directory if it doesn't exist
    os.makedirs(folder_path, exist_ok=True)

    # Check if the file already exists
    if os.path.exists(file_path):
        logger.debug(f"File '{file_name}' already exists at '{file_path}'. Skipping download.")
        return file_path

    # Download the file
    try:
        response = requests.get(secure_url)
        if response.status_code == 200:
            with open(file_path, 'wb') as file:
                file.write(response.content)
            logger.debug(f"File '{file_name}' downloaded successfully and saved to '{file_path}'.")
            return file_path
        else:
            logger.error(f"Failed to download file. Status code: {response.status_code}")
    except requests.exceptions.RequestException as e:
        logger.error(f"Error during download: {e}")
    
    return None

def create_attachment_mapping(bd_attachments, fs_ticket, bd_id):
    freshservice_id = fs_ticket['id']
    uploaded_attachment_details = {attachment['name']: attachment for attachment in fs_ticket.get('attachments', [])}

    """Create a mapping of bd_attachment_id to Freshservice attachment details."""
    bd_to_fs_mapping = {}

    # Log the file names from Freshservice ticket for troubleshooting
    freshservice_attachment_names = [attachment['name'] for attachment in fs_ticket.get('attachments', [])]
    logger.debug(f"Freshservice ticket attachments: {freshservice_attachment_names}")
    
    # Log the uploaded attachments for troubleshooting
    logger.debug(f"Uploaded attachment details: {uploaded_attachment_details}")

    # Iterate over BossDesk attachments to match them to Freshservice attachments
    for attachment in bd_attachments:
        bd_attachment_id = attachment['id']
        original_file_name = attachment['name']
        
        # Rebuild the file name as Freshservice stores it (with spaces replaced by underscores)
        file_extension = os.path.splitext(original_file_name)[1]
        
        # Replace spaces with underscores for the comparison
        transformed_file_name = original_file_name.replace(" ", "_").replace("~","_").replace("+","_").replace(",","_").replace("]","_").replace("[","_").replace("@","_").replace("&","_").replace("#","_")
        expected_fs_file_name = f'{os.path.splitext(transformed_file_name)[0]}_{bd_attachment_id}{file_extension}'
        
        logger.debug(f"Looking for matching FS attachment for BossDesk file '{expected_fs_file_name}'")

        # Try to find the corresponding fs_attachment by the expected file name
        fs_attachment_details = uploaded_attachment_details.get(expected_fs_file_name) or next(
            (fs_attachment for fs_attachment in fs_ticket['attachments'] if fs_attachment['name'] == expected_fs_file_name),
            None
        )

        if fs_attachment_details:
            bd_to_fs_mapping[bd_attachment_id] = fs_attachment_details
            logger.debug(f"Matched BossDesk attachment '{original_file_name}' (id: {bd_attachment_id}) with Freshservice attachment '{expected_fs_file_name}' (FS id: {fs_attachment_details['id']})")
        else:
            logger.warning(f"No match found for BossDesk attachment '{expected_fs_file_name}' in Freshservice")

    logger.debug(f"Final mapping of attachments: {bd_to_fs_mapping}")

    # Save the mapping to a file
    save_to_file(bd_to_fs_mapping, 'attachments.json', f'cache/tickets/{bd_id}')
    
    # Remove all files from the attachments folder after processing
    attachment_folder = f'cache/tickets/{bd_id}/attachments'

    if os.path.exists(attachment_folder) and os.path.isdir(attachment_folder):
        logger.debug(f"Removing all files from the attachment folder: {attachment_folder}")
        
        # Iterate over the files and remove them
        for file_name in os.listdir(attachment_folder):
            file_path = os.path.join(attachment_folder, file_name)
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
                    logger.debug(f"Deleted file: {file_path}")
                elif os.path.isdir(file_path):
                    shutil.rmtree(file_path)  # If there are subdirectories, delete them as well
                    logger.debug(f"Deleted directory: {file_path}")
            except Exception as e:
                logger.error(f"Error deleting file {file_path}: {e}")
    else:
        logger.warning(f"Attachment folder {attachment_folder} does not exist or is not a directory.")

    logger.info(f'Completed attachment mapping for {fs_ticket["id"]}')
    return bd_to_fs_mapping

def is_comment_in_notes(comment, fs_notes):
    """Check if comment.created_at matches any note's created_at, safely handling empty lists."""
    # Return False if notes is an empty list
    if not fs_notes:
        return False,None

    # Extract the created_at time from the comment
    comment_created_at = comment.get('created_at')
    
    # Truncate milliseconds if present
    if comment_created_at:
        comment_created_at = comment_created_at[:19] + 'Z'  # Keep only up to seconds (ignore milliseconds)

    # Compare against each note's created_at
    for fs_note in fs_notes:
        note_created_at = fs_note.get('created_at')
        if note_created_at:
            # Truncate milliseconds from note_created_at
            note_created_at = note_created_at[:19] + 'Z'  # Adjust to match the format without milliseconds

            # Check if they match
            if comment_created_at == note_created_at:
                return True,fs_note.get('id')

    return False,None

def escape_csv_value(value):
    """Escape quotes and wrap value in a single pair of double quotes for safe CSV writing."""
    if value is None:  # If the value is None, return an empty string
        return ''
    if isinstance(value, str):
        # Escape internal quotes
        value = value.replace('"', '""')
        return value  # Return the value without additional wrapping
    return str(value)  # Convert other types to string as is

def flatten_object(obj, parent_key=''):
    """Flatten a nested dictionary into a flat dictionary."""
    flat_obj = {}
    for key, value in obj.items():
        full_key = f"{parent_key}_{key}" if parent_key else key  # Build the full key name
        
        if isinstance(value, dict):  # If value is a dictionary, flatten it recursively
            flat_obj.update(flatten_object(value, full_key))
        elif isinstance(value, list):  # If value is a list, convert to string
            flat_obj[full_key] = escape_csv_value(f"[{', '.join(map(str, value))}]")
        else:  # For primitive types, escape the value and add it
            flat_obj[full_key] = escape_csv_value(value)
    return flat_obj

def write_objects_to_csv(objects, csv_filename, column_order=None):
    """Write an array of objects (dictionaries) to a CSV file.
    
    Args:
        objects: List of dictionaries to write to CSV.
        csv_filename: The name of the CSV file to write to.
        column_order: Optional list of column names specifying the desired order.
    """
    if not objects:
        print("No objects to write.")
        return
    
    # Open the CSV file for writing
    with open(csv_filename, mode='w', newline='', encoding='utf-8') as csv_file:
        writer = csv.writer(csv_file, quoting=csv.QUOTE_MINIMAL)
        
        # Process each object and gather all possible field names
        all_fieldnames = set()
        processed_objects = []
        for obj in objects:
            flat_obj = flatten_object(obj)
            processed_objects.append(flat_obj)
            all_fieldnames.update(flat_obj.keys())
        
        # Sort fieldnames according to the specified order, followed by alphanumeric ordering
        all_fieldnames = list(all_fieldnames)
        if column_order:
            ordered_fieldnames = [field for field in column_order if field in all_fieldnames]
            remaining_fieldnames = sorted(set(all_fieldnames) - set(column_order))
            all_fieldnames = ordered_fieldnames + remaining_fieldnames
        else:
            all_fieldnames = sorted(all_fieldnames)
        
        # Write the header (field names)
        writer.writerow(all_fieldnames)
        
        # Write each object's data
        for flat_obj in processed_objects:
            row = [flat_obj.get(field, '') for field in all_fieldnames]
            writer.writerow(row)

import csv
import datetime
import os

def write_flat_objects_to_csv(objects, base_filename):
    """Write flat dictionaries to a CSV file with a timestamped filename.
    
    Args:
        objects: List of flat dictionaries.
        base_filename: Base name for the file (without timestamp or extension).
    
    Returns:
        The full path to the CSV file written.
    """
    if not objects:
        print("No objects to write.")
        return None

    # Build filename with timestamp
    timestamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')
    filename = f"{base_filename}_{timestamp}.csv"
    
    # Use keys from the first object in order
    fieldnames = list(objects[0].keys())

    with open(filename, mode='w', newline='', encoding='utf-8') as csv_file:
        writer = csv.writer(csv_file, quoting=csv.QUOTE_MINIMAL)
        writer.writerow(fieldnames)  # Header row

        for obj in objects:
            row = [obj.get(field, '') for field in fieldnames]
            writer.writerow(row)

    return os.path.abspath(filename)


def write_objects_to_xlsx(objects, xlsx_filename, column_order=None, filter_conditions=None):
    """Write an array of objects (dictionaries) to an XLSX file.
    
    Args:
        objects: List of dictionaries to write to XLSX.
        xlsx_filename: The name of the XLSX file to write to.
        column_order: Optional list of column names specifying the desired order.
        filter_conditions: Optional dictionary specifying the filter conditions for the autofilter.
                          Format: {column_name: condition}
    """
    if not objects:
        print("No objects to write.")
        return
    
    # Create an XLSX file for writing
    workbook = None
    try:
        workbook = xlsxwriter.Workbook(xlsx_filename)
        worksheet = workbook.add_worksheet()
        
        # Process each object and gather all possible field names
        all_fieldnames = set()
        processed_objects = []
        for obj in objects:
            flat_obj = flatten_object(obj)
            processed_objects.append(flat_obj)
            all_fieldnames.update(flat_obj.keys())
        
        # Sort fieldnames according to the specified order, followed by alphanumeric ordering
        all_fieldnames = list(all_fieldnames)
        if column_order:
            ordered_fieldnames = [field for field in column_order if field in all_fieldnames]
            remaining_fieldnames = sorted(set(all_fieldnames) - set(column_order))
            all_fieldnames = ordered_fieldnames + remaining_fieldnames
        else:
            all_fieldnames = sorted(all_fieldnames)
        
        # Write the header (field names)
        for col_num, fieldname in enumerate(all_fieldnames):
            worksheet.write(0, col_num, fieldname)
            # Set column width to auto-adjust based on fieldname length
            worksheet.set_column(col_num, col_num, max(len(fieldname) + 2, 15))
        
        # Write each object's data
        for row_num, flat_obj in enumerate(processed_objects, start=1):
            for col_num, fieldname in enumerate(all_fieldnames):
                value = flat_obj.get(fieldname, '')
                if isinstance(value, (int, float)):
                    worksheet.write_number(row_num, col_num, value)
                elif isinstance(value, str) and re.match(r'^-?\d+(\.\d+)?$', value):
                    # If the value is a string representing a number, write it as a number
                    worksheet.write_number(row_num, col_num, float(value))
                else:
                    worksheet.write(row_num, col_num, value)
        
        # Apply autofilter to the entire dataset
        worksheet.autofilter(0, 0, len(processed_objects), len(all_fieldnames) - 1)
        
        # Apply filter conditions if provided
        if filter_conditions:
            for column_name, condition in filter_conditions.items():
                if column_name in all_fieldnames:
                    col_index = all_fieldnames.index(column_name)
                    worksheet.filter_column(col_index, condition)
                    
                    # Hide rows that don't match the filter criteria
                    for row_num, flat_obj in enumerate(processed_objects, start=1):
                        value = flat_obj.get(column_name, '')
                        # Convert numeric strings to floats for evaluation
                        if isinstance(value, str) and re.match(r'^-?\d+(\.\d+)?$', value):
                            value = float(value)
                        if not eval(condition.replace('x', f'value')):
                            worksheet.set_row(row_num, options={'hidden': True})
        
        # Autofit columns
        worksheet.autofit()
    finally:
        # Close the workbook
        if workbook:
            workbook.close()





def load_csv_as_dict_array(file_path):
    with open(file_path, mode='r', newline='', encoding='utf-8-sig') as file:
        reader = csv.DictReader(file)
        data = [row for row in reader]
    return data

def compile_relationships_payload(relationships):
    payload = {"relationships": []}

    for item in relationships:
        # Map fields from each line to the desired payload format
        relationship = {
            "relationship_type_id": int(item["relationship_type_id"]),
            "primary_id": int(item["primary_id"]),
            "primary_type": "asset",
            "secondary_id": int(item["secondary_id"]),
            "secondary_type": "asset" 
        }
        payload["relationships"].append(relationship)

    return payload

def find_by_id(items, id_value):
    return next((item for item in items if item.get("id") == id_value), None)