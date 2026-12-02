import streamlit as st
import requests
import os

# set the API endpoint URL, defaulting to localhost if not set in environment variables
API_URL = os.getenv("API_URL", "http://127.0.0.1:3000/api/projects?pageNumber=1&v=1")
# declare lists for dropdowns (status values)
STATUS_OPTIONS = ["ALL", "DONE", "IN PROGRESS", "TO DO"]

# configure the streamlit app layout and title
st.title("Project List")
st.subheader("Fetch and display projects from the API")

# Authentication > handle credentials with an input field
st.sidebar.header("API Credentials")
username = st.sidebar.text_input("Username")
password = st.sidebar.text_input("Password", type="password")

# Filters > create select box for status and input for page number
with st.container(horizontal=True):
    status = st.selectbox("Status", STATUS_OPTIONS)
    page_number = st.number_input("Page Number", min_value=1, value=1, step=1)

# Handle an API call and display results
# Click a button
if st.button("Load Projects"):
    # prepare request filters
    params = {"pageNumber": page_number } # always include page number in the request
    if status != "ALL": # dynamic filter, added only if users doesn't select "ALL"
        params["status"] = status
    try:
        # make the API request with basic authentication
        response = requests.get(
            API_URL,
            params=params,
            auth=(username, password) # provided credentials for basic auth
        )
        response.raise_for_status()  # raise an error for bad responses
    except requests.RequestException as e:
        st.error(f"Could not load projects: {e}")
    else:
        # parse the JSON response
        projects = response.json()
        st.caption(f"Found {len(projects)} projects")

        if projects:
            # display the projects in a table format
            st.dataframe(
                [
                    {
                        "Name": project["name"],
                        "Status": project["status"],
                        "DueDate": project["due_date"],
                    }
                    for project in projects
                ],
                hide_index=True
            )
        else:
            st.info("No projects found for the selected filters.")