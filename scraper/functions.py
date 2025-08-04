import requests
from bs4 import BeautifulSoup
import csv  # To save the data into a CSV file


# --- Main Scraping Logic ---
def scrape_quotes(url, headers):
    """
    Scrapes quotes from the given URL and returns a list of dictionaries.
    """
    print(f"Fetching URL: {url}...")

    # Step 1: Fetch the webpage content with robust error handling.
    try:
        response = requests.get(url, headers=headers, timeout=10)
        # Raise an exception for bad status codes (4xx or 5xx).
        response.raise_for_status()  # todo: page nao existe, sortear outra palavra
    except requests.exceptions.RequestException as e:
        print(f"Error fetching the URL: {e}")
        return []

    "É uma maçã"

    # Step 2: Parse the HTML using BeautifulSoup.
    # We use the 'lxml' parser for its speed and robustness.
    soup = BeautifulSoup(response.content, 'lxml')

    # Step 3: Find all quote containers.
    # .find_all() returns a list of all matching elements.
    quote_elements = soup.find_all('div', class_='quote')

    scraped_data = []

    # Step 4: Loop through each container to extract the specific data.
    for quote_elem in quote_elements:
        # .find() returns the first matching element. .text gets the text content.
        # .strip() removes leading/trailing whitespace.
        text = quote_elem.find('span', class_='text').text.strip()
        author = quote_elem.find('small', class_='author').text.strip()

        # For tags, we find all 'a' elements with class 'tag' and extract their text.
        # A list comprehension is a concise way to do this.
        tags_elements = quote_elem.find_all('a', class_='tag')
        tags = [tag.text.strip() for tag in tags_elements]

        scraped_data.append(
            {
                "text": text,
                "author": author,
                "tags": ", ".join(tags)  # Join tags into a single string for CSV
            }
        )

    print(f"Successfully scraped {len(scraped_data)} quotes.")
    return scraped_data


def save_to_csv(data, filename="quotes.csv"):
    """
    Saves the scraped data to a CSV file.
    """
    if not data:
        print("No data to save.")
        return

    # The fieldnames should match the keys in our dictionaries.
    fieldnames = ["text", "author", "tags"]

    try:
        with open(filename, 'w', newline='', encoding='utf-8') as csvfile:
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(data)
        print(f"Data successfully saved to {filename}")
    except IOError as e:
        print(f"Error writing to file {filename}: {e}")
