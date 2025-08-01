import os
import json
import requests
import time
import base64
import logging
import fs_utilities
import sqllite_helper

# Get the root logger or module logger
logger = logging.getLogger() # or logger = logging.getLogger()



def check_and_load_cache(overwrite=False):
    """Check if files exist, load them into cache, or create and save them as needed."""
    global cache
    files = {
        'requesters': 'requesters.json',
        'locations': 'locations.json',
        'departments': 'departments.json',
        'groups': 'groups.json',
        'agents': 'agents.json'
    }

    cache = {}

    # Parameters for various data fetches
    params_dict = {
        'requesters': {"include_agents": "true"},
        'locations': {},
        'departments': {},
        'groups': {},
        'agents': {}
    }

    for key, filename in files.items():
        if fs_utilities.file_exists(filename) and not overwrite:
            logger.debug(f"Loading {key} from {filename}.")
            cache[key] = fs_utilities.load_from_file(filename)
        else:
            logger.debug(f"{filename} not found or overwrite enabled. Fetching and saving {key}.")
            fetch_function = globals().get(f'get_{key}')
            if fetch_function:
                params = params_dict.get(key, {})
                data = fetch_function(writefile=True, params=params) 
                cache[key] = data  # Fetch and save the data
                fs_utilities.write_objects_to_csv(data,f'{key}.csv')
                
def get_requesters(writefile=False, params=None):
    """Fetch requesters data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('requesters', writefile=writefile, filename='requesters.json', params=params)


def get_departments(writefile=False, params=None):
    """Fetch requesters data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('departments', writefile=writefile, filename='requesters.json', params=params)

def get_tickets(writefile=False, params=None):
    """Fetch requesters data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('tickets', writefile=writefile, filename=None, params=params, limited=False)

def get_tickets_time(writefile=False, params=None):
    """Fetch requesters data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('tickets', writefile=writefile, filename=None, params=params, limited=False)

def get_tickets_filter(writefile=False, params=None):
    """Fetch requesters data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('tickets/filter', writefile=writefile, filename=None, params=params, limited=False)

def get_ticket_with_conversations(freshservice_id):
    return fs_utilities.fetch_data('tickets/'+str(freshservice_id), writefile=False, filename=None, params={"include":"conversations"}, limited=False,pagination=False)

def get_locations(writefile=False, params=None):
    """Fetch locations data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('locations', writefile=writefile, filename='locations.json', params=params)

def delete_ticket(ticket):
    fs_utilities.make_request_fs("DELETE","tickets/"+str(ticket))
    logger.debug("Deleted:" +str(ticket))

def get_departments(writefile=False, params=None):
    """Fetch departments data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('departments', writefile=writefile, filename='departments.json', params=params)

def get_groups(writefile=False, params=None):
    """Fetch groups data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('groups', writefile=writefile, filename='groups.json', params=params)

def get_agents(writefile=False, params=None):
    """Fetch agents data."""
    if params is None:
        params = {}
    return fs_utilities.fetch_data('agents', writefile=writefile, filename='agents.json', params=params)

def createNote(bd_comment,freshservice_id,files=None):
    bd_comment.pop("mappedAttachments",None)
    bd_comment.pop("files",None)
    bd_comment.pop("attachments",None)
    if files:
        if bd_comment.get('private') == True:
            bd_comment['private'] = 'true'
        else:
            bd_comment['private'] = 'false'

    response = fs_utilities.make_request_fs('POST',f"tickets/{freshservice_id}/notes",bd_comment,files=files)
    if response:
        return response.get('conversation').get('id')
    else:
        return False

def sendTicket_Freshservice(payload,freshservice_id=None,files=None,action=None):
    response = {}
    if action =="Create":
        #logger.info(f"Ticket Creation avoided: {fs_payload['custom_fields']['bossdeskid']}")
        logger.info(f"Creating Ticket: {payload['subject']}")
        response = fs_utilities.make_request_fs('POST','tickets',payload=payload,files=files)
        
    if action =="Update":
        response = fs_utilities.make_request_fs('PUT',f'tickets/{freshservice_id}',payload=payload,files=files)
        
    fs_ticket = response['ticket']
    return fs_ticket



def check_and_load_cacheDB(conn=None,overwrite=False,reload_tickets=False,ticket_filter=None):
    if not conn:
       conn = sqllite_helper.connect_db()
    process_ticket_fields(conn,2) #get all field options for tickets in workspace 2
    """Check if files exist, load them into cache, or create and save them as needed."""
    global cache
    files = {
        'requesters': 'requesters.json',
        'locations': 'locations.json',
        'departments': 'departments.json',
        'groups': 'groups.json',
        'agents': 'agents.json',
        'tickets':''
    }

    cache = {}

    # Parameters for various data fetches
    params_dict = {
        'requesters': {"include_agents": "true"},
        'locations': {},
        'departments': {},
        'groups': {},
        'agents': {},
        'tickets': ticket_filter
    }

    for key, filename in files.items():

        db_has_data = bool(sqllite_helper.count_table_rows(conn, key))
        skip_condition = (
            db_has_data
            and not overwrite
            and (key != "tickets" or not reload_tickets)
            )

        if skip_condition:            
            logger.info(f"{key} in database.")
        else:
            logger.info(f"{key} not found or overwrite enabled. Fetching {key}.")
            fetch_function = globals().get(f'get_{key}')
            if fetch_function:
                params = params_dict.get(key, {})
                data = fetch_function(writefile=False, params=params)
                sqllite_helper.create_or_update_table(conn,key,flatten_custom_fields_array(data))
            else:
                logger.error("No Function Found: "+key)
    
    cache = sqllite_helper.load_all_tables_to_cache(conn)
    enrich_tickets(cache=cache,conn=conn)

    return cache
def flatten_custom_fields_array(records):
    """
    For each record in the list, flatten its 'custom_fields' into top-level keys
    prefixed with 'custom_fields_'.

    Args:
        records (list[dict]): List of records to process.

    Returns:
        list[dict]: Modified records with custom_fields flattened.
    """
    for record in records:
        custom_fields = record.get("custom_fields", {})
        if custom_fields:
            if isinstance(custom_fields, str):
                for key, value in json.loads(custom_fields).items():
                    record[f"custom_fields_{key}"] = value
            elif isinstance(custom_fields, dict):
                for key, value in custom_fields.items():
                    record[f"custom_fields_{key}"] = value

    return records

def enrich_tickets(cache, conn):
    enriched = []

    for ticket in cache.get('tickets', []):
        # We modify the original ticket so the cache is updated live
        enriched_ticket = ticket

        # Top-level fields
        mappings = {
            "group_id": ("groups", "group_id"),
            "department_id": ("departments", "department_id"),
            "requester_id": ("requesters", "requester_id"),
            "responder_id": ("agents", "responder_id"),
            "requested_for_id": ("requesters", "requested_for_id"),
            "priority": ("priority", "priority"),
            "impact": ("impact", "impact"),
            "urgency": ("urgency", "urgency"),
            "status": ("status", "status"),
            "source": ("source", "source"),
            "workspace_id": ("workspace", "workspace_id")
        }

        for field, (cache_key, original_field) in mappings.items():
            id_value = ticket.get(field)
            #item = cache.get(cache_key, {}).get(id_value)
            item = fs_utilities.find_by_id(cache.get(cache_key, []), id_value)

            if cache_key == "requesters" or cache_key == "agents":
                if item:
                    enriched_ticket[f"{original_field}_name"] = f"{item.get('first_name', '')} {item.get('last_name', '')}".strip()
                    enriched_ticket[f"{original_field}_email"] = item.get("primary_email") if cache_key == "requesters" else item.get("email")
            elif cache_key in ["departments", "groups", "location"]:
                if item:
                    enriched_ticket[f"{original_field}_name"] = item.get("name")
            else:
                if item:
                    enriched_ticket[f"{original_field}_name"] = item.get("value")

        # Custom fields
        custom_fields = ticket.get("custom_fields", {})
        custom_mappings = {
            "resolution_code": ("resolution_code", "resolution_code"),
            "best_contact": ("PreferredContactMethod", "best_contact"),
            "onboarding_approval": ("onboarding_approval", "onboarding_approval")
        }

        for field, (cache_key, original_field) in custom_mappings.items():
            id_value = json.loads(custom_fields).get(field)
            value = fs_utilities.find_by_id(cache.get(cache_key, []), id_value)
            #value = cache.get(cache_key, {}).get(id_value)
            enriched_ticket[f"{original_field}_name"] = value

        enriched.append(enriched_ticket)

    # Write to database
    sqllite_helper.create_or_update_table(conn, "tickets", enriched)

def enrich_time_entries(cache, conn):
    enriched = []

    for entry in cache.get("time_entries", []):
        enriched_entry = entry  # modify in place

        mappings = {
            "agent_id": ("agents", "agent_id"),
            "executed_by_id": ("agents", "executed_by_id"),
        }

        for field, (cache_key, original_field) in mappings.items():
            id_value = entry.get(field)
            item = fs_utilities.find_by_id(cache.get(cache_key, []), id_value)

            if cache_key == "agents" and item:
                enriched_entry[f"{original_field}_name"] = f"{item.get('first_name', '')} {item.get('last_name', '')}".strip()
                enriched_entry[f"{original_field}_email"] = item.get("email")
            else:
                enriched_entry[f"{original_field}_name"] = item

        enriched.append(enriched_entry)

    sqllite_helper.create_or_update_table(conn, "time_entries", enriched)


def process_ticket_fields(conn,workspace):
    data = fs_utilities.make_request_fs("GET",f"ticket_form_fields?workspace_id={workspace}")
    for field in data.get("ticket_fields", []):
        label = field.get("label", "").lower()
        # Skip fields with label "Department" or "Category" (case-insensitive)
        if label.lower() in ("department", "category","group","location","department"):
            continue

        choices = field.get("choices", [])
        if choices:  # Only process fields that have a non-empty choices list
            transformed_choices = []
            for choice in choices:
                # Build a dictionary with keys: id, display_id, and value.
                # Note: Some choices may not have "display_id", so we use .get() to allow a default of None.
                transformed_choice = {
                    "id": choice.get("id"),
                    "display_id": choice.get("display_id") or choice.get("id"),
                    "value": choice.get("value")
                }
                transformed_choices.append(transformed_choice)

            # Call the function to update/create the table
            # Passing the field's label and the list of transformed choices
            sqllite_helper.create_or_update_table(conn, label, transformed_choices)


def get_KBs(secondary=None):    
    solutions = []
    solution_categories = []
    solution_folders = []

    kb_categories = fs_utilities.fetch_data("solutions/categories",secondary=secondary)
    solution_categories = kb_categories  # Already a list of categories

    for category in kb_categories:
        cat_params = {"category_id": category["id"]}
        folders = fs_utilities.fetch_data("solutions/folders", None, cat_params,secondary=secondary)

        for folder in folders:
            # Add folder with category name
            folder_with_cat = folder.copy()
            folder_with_cat["category_name"] = category["name"]
            solution_folders.append(folder_with_cat)

            kb_params = {"folder_id": folder["id"]}
            articles = fs_utilities.fetch_data("solutions/articles", None, kb_params,secondary=secondary)

            for article in articles:
                # Add article with folder and category name
                article_with_info = article.copy()
                article_with_info["folder_name"] = folder["name"]
                article_with_info["category_name"] = category["name"]
                solutions.append(article_with_info)


    return solutions,solution_categories,solution_folders            