"""
Python helper class for creating Adaptive Cards from template and data files.
"""
import json
import os
from typing import Dict, Any, List
import uuid

class AdaptiveCardHelper:
    """A helper class for creating adaptive cards from templates and data."""
    
    def __init__(self, template_path: str = "src/card_template/card.json", data_path: str = "src/card_template/card.data.json"):
        """
        Initialize the AdaptiveCardHelper with paths to template and data files.
        Args:
            template_path (str): Path to the adaptive card template JSON file
            data_path (str): Path to the data JSON file
        """
        self.template_path = template_path
        self.data_path = data_path
        self.template = None
        self.data = None
        # Load the template and data
        self._load_template()
        self._load_data()
    
    def _load_template(self):
        """Load the adaptive card template from JSON file."""
        try:
            with open(self.template_path, 'r', encoding='utf-8') as f:
                self.template = json.load(f)
        except FileNotFoundError:
            raise FileNotFoundError(f"Template file not found: {self.template_path}")
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in template file: {e}")
    
    def _load_data(self):
        """Load the data from JSON file."""
        try:
            with open(self.data_path, 'r', encoding='utf-8') as f:
                self.data = json.load(f)
        except FileNotFoundError:
            raise FileNotFoundError(f"Data file not found: {self.data_path}")
        except json.JSONDecodeError as e:
            raise ValueError(f"Invalid JSON in data file: {e}")
    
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
        import re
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
    
    def _process_card_element(self, element: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a single card element, replacing placeholders with data.
        Args:
            element (Dict[str, Any]): Card element to process
        Returns:
            Dict[str, Any]: Processed element
        """
        processed = element.copy()
        # Handle different element types
        if element.get('type') == 'TextBlock':
            if 'text' in processed:
                processed['text'] = self._replace_placeholders(processed['text'], self.data)
        elif element.get('type') == 'ColumnSet':
            if 'columns' in processed:
                processed['columns'] = [
                    self._process_column(column) for column in processed['columns']
                ]
        elif element.get('type') == 'Action.OpenUrl':
            if 'url' in processed:
                processed['url'] = self._replace_placeholders(processed['url'], self.data)
            if 'title' in processed:
                processed['title'] = self._replace_placeholders(processed['title'], self.data)
        # Handle Container elements which may contain nested items
        elif element.get('type') == 'Container':
            if 'items' in processed:
                processed['items'] = [
                    self._process_card_element(item) for item in processed['items']
                ]
        return processed
    
    def _process_column(self, column: Dict[str, Any]) -> Dict[str, Any]:
        """Process a column element."""
        processed = column.copy()
        if 'items' in processed:
            processed['items'] = [
                self._process_card_element(item) for item in processed['items']
            ]
        return processed
    
    def _process_body(self, body: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Process the body of the card."""
        processed_body = []
        for element in body:
            processed_body.append(self._process_card_element(element))
        return processed_body
    
    def generate_card(self) -> Dict[str, Any]:
        """
        Generate the final adaptive card by replacing placeholders with data.
        Returns:
            Dict[str, Any]: Final adaptive card with data filled in
        """
        if not self.template or not self.data:
            raise ValueError("Template or data not loaded")
        # Create a copy of the template to avoid modifying the original
        final_card = self.template.copy()
        # Process the body
        if 'body' in final_card:
            final_card['body'] = self._process_body(final_card['body'])
        # Process the actions
        if 'actions' in final_card:
            final_card['actions'] = [
                self._process_card_element(action) for action in final_card['actions']
            ]
        # Add copy functionality to the actions
        self._add_copy_functionality(final_card)
        return final_card
    
    def _add_copy_functionality(self, card: Dict[str, Any]):
        """Add copy functionality to the card actions."""
        actions = card.get('actions', [])
        filtered_actions = []
        
        for action in actions:
            # Skip existing copy actions
            if action.get('title') != 'Copy Message Content':
                filtered_actions.append(action)
        
        # Add new copy action at the end
        copy_action = {
            "type": "Action.Submit",
            "title": "Copy Message Content",
            "data": {
                "action": "copyContent"
            }
        }
        
        filtered_actions.append(copy_action)
        card['actions'] = filtered_actions
    
    def save_card(self, output_path: str = "generated_card.json"):
        """
        Save the generated card to a JSON file.
        Args:
            output_path (str): Path to save the generated card
        """
        card = self.generate_card()
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(card, f, indent=2, ensure_ascii=False)
    
    def get_card_json(self) -> str:
        """
        Get the generated card as a JSON string.
        Returns:
            str: JSON string representation of the card
        """
        card = self.generate_card()
        return json.dumps(card, indent=2, ensure_ascii=False)
    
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
if __name__ == "__main__":
    # Create helper instance
    helper = AdaptiveCardHelper()
    # Generate card
    card = helper.generate_card()
    # Print or save
    print(json.dumps(card, indent=2))
    # Or save to file
    # helper.save_card("output_card.json")
