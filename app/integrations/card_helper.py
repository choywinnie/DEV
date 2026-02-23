"""
Python helper class for creating Adaptive Cards from template and data files.
"""
import json
import os
from typing import Dict, Any, List
import uuid
import re

class AdaptiveCardHelper:
    """A helper class for creating adaptive cards from templates and data."""
    
    def __init__(self, template_path: str):
        """
        Initialize the AdaptiveCardHelper with paths to template and data files.
        Args:
            template_path (str): Path to the adaptive card template JSON file
            data_path (str): Path to the data JSON file
        """
        self.template_path = template_path
        #self.data_path = data_path
        self.template = None
        self.data = None
        # Load the template and data
        self._load_template()
        #self._load_data()
    
    def _load_template(self):
        """Load the adaptive card template from JSON file."""
        try:
            with open(self.template_path, 'r', encoding='utf-8') as f:
                self.template = json.load(f)
        except FileNotFoundError:
            raise FileNotFoundError(f"Template file not found: {self.template_path}")
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in template file: {e}")  
    
    def _replace_placeholders(self, text: str, data: Dict[str, Any]) -> str:
        """
        Replace placeholders in text with actual data values.
        Args:
            text (str): Text containing placeholders like ${key.subkey}
            data (Dict[str, Any]): Data dictionary
        Returns:
            str: Text with placeholders replaced
        """
        result = text
        # Handle array indexing like ${resolutionSteps[0]}
        array_pattern = r'\$\{([a-zA-Z0-9_]+)\[([0-9]+)\]\}'
        matches = re.findall(array_pattern, result)
        for var_name, index in matches:
            if var_name in data and isinstance(data[var_name], list) and len(data[var_name]) > int(index):
                replacement = str(data[var_name][int(index)])
                result = result.replace(f"${{{var_name}[{index}]}}", replacement)
        # Handle simple key references like ${incident.number}
        # Find all placeholders in the text
        key_pattern = r'\$\{([a-zA-Z0-9_.]+)\}'
        matches = re.findall(key_pattern, result)
        for key_path in matches:
            # Split the key path (e.g., "incident.number" becomes ["incident", "number"])
            keys = key_path.split('.')
            value = data
            try:
                # Navigate through nested dictionaries
                for key in keys:
                    value = value[key]
                # Convert to string for replacement
                replacement = str(value)
                # Use re.sub to replace all occurrences
                result = re.sub(r'\$\{' + re.escape(key_path) + r'\}', replacement, result)
            except (KeyError, TypeError):
                # If key not found or invalid, leave placeholder as is
                continue
        return result
    
    def _process_card_element(self, element: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a single card element, replacing placeholders with data.
        Args:
            element (Dict[str, Any]): Card element to process
            data (Dict[str, Any]): Dynamic data
        Returns:
            Dict[str, Any]: Processed element
        """
        processed = element.copy()
        # Handle different element types
        if element.get('type') == 'TextBlock':
            if 'text' in processed:
                processed['text'] = self._replace_placeholders(processed['text'], data)
        elif element.get('type') == 'ColumnSet':
            if 'columns' in processed:
                processed['columns'] = [
                    self._process_column(column, processed) for column in processed['columns']
                ]
        elif element.get('type') == 'Action.OpenUrl':
            if 'url' in processed:
                processed['url'] = self._replace_placeholders(processed['url'], data)
            if 'title' in processed:
                processed['title'] = self._replace_placeholders(processed['title'], data)
        # Handle Container elements which may contain nested items
        elif element.get('type') == 'Container':
            if 'items' in processed:
                processed['items'] = [
                    self._process_card_element(item, data) for item in processed['items']
                ]
        return processed
    
    def _process_column(self, column: Dict[str, Any], data: Dict[str, Any]) -> Dict[str, Any]:
        """Process a column element."""
        processed = column.copy()
        if 'items' in processed:
            processed['items'] = [
                self._process_card_element(item, data) for item in processed['items']
            ]
        return processed
    
    def generate_card(self, data: Dict[str, Any]) -> Dict[str, Any]:
        """
        Generate the final adaptive card by replacing placeholders with data.
        Returns:
            Dict[str, Any]: Final adaptive card with data filled in
        """
        if not self.template or not data:
            raise ValueError("Template or data not loaded")
        # Create a copy of the template to avoid modifying the original
        final_card = self.template.copy()
        # Process the body
        if 'body' in final_card:
            final_card['body'] = [ self._process_card_element(element, data) for element in final_card['body'] ]
        # Process the actions
        if 'actions' in final_card:
            final_card['actions'] = [
                self._process_card_element(action, data) for action in final_card['actions']
            ]

        return final_card
    
    @staticmethod
    def extract_card_text_content(self, card_json: Dict[str, Any]) -> str:
        """Extract all text content from the card for copying."""
        content_parts = []
        
        def process_items(items):
            for item in items:
                if item.get("type") == "TextBlock":
                    text = item.get("text", "")
                    if text:
                        content_parts.append(text)
                elif item.get("type") == "Container" and "items" in item:
                    process_items(item["items"])
                elif item.get("type") == "ColumnSet" and "columns" in item:
                    for column in item["columns"]:
                        if "items" in column:
                            process_items(column["items"])
        
        body = card_json.get("body", [])
        process_items(body)
        return "\n\n".join(content_parts)

# Example usage
# if __name__ == "__main__":
#     # Create helper instance
#     helper = AdaptiveCardHelper()
#     # Generate card
#     card = helper.generate_card()
#     # Print or save
#     print(json.dumps(card, indent=2))
#     # Or save to file
#     # helper.save_card("output_card.json")
