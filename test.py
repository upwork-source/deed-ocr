#!/usr/bin/env python3
"""
Regenerate chain_of_title.csv from existing analysis files
"""

import sys
import json
from pathlib import Path
sys.path.append(str(Path(__file__).parent))

from stage_3_mineral_tracking import MineralInterestTracker, ChainOfTitleEntry

def regenerate_chain_of_title(results_dir: str):
    """Regenerate chain of title CSV from existing analysis files"""
    
    results_path = Path(results_dir)
    
    # Find the grantor directory
    grantor_dirs = list(results_path.glob("GRANTOR_*"))
    if not grantor_dirs:
        print("No GRANTOR directories found")
        return
    
    for grantor_dir in grantor_dirs:
        print(f"Processing: {grantor_dir}")
        
        # Create a new tracker instance
        tracker = MineralInterestTracker()
        tracker.chain_of_title = []  # Reset chain
        
        # Load the final results to get initial data
        final_results_file = grantor_dir / "final_mineral_tracking_results.json"
        if not final_results_file.exists():
            print(f"No final results found in {grantor_dir}")
            continue
            
        with open(final_results_file, 'r') as f:
            final_results = json.load(f)
        
        initial_data = final_results.get("initial_data", {})
        initial_grantor = final_results.get("initial_grantor", "")
        
        # Add initial entry
        tracker.add_initial_entry(initial_data, [initial_grantor])
        
        # Find all analysis files
        analysis_files = list(grantor_dir.rglob("*_analysis.json"))
        print(f"Found {len(analysis_files)} analysis files")
        
        # Process each analysis file
        for analysis_file in sorted(analysis_files):
            with open(analysis_file, 'r') as f:
                analysis = json.load(f)
            
            # Add conveyance entry if it's relevant
            if analysis.get("property_match") and analysis.get("conveys_interest"):
                # Set a default current MI for the entry
                current_mi = 100.0  # You might want to calculate this properly
                generation = 1  # You might want to extract this from the path
                
                # Create target property from initial data
                target_property = {
                    "Township": initial_data.get("Township"),
                    "Range": initial_data.get("Range"), 
                    "Section": initial_data.get("Section"),
                    "aliquot": initial_data.get("aliquot")
                }
                
                tracker.add_conveyance_entry(analysis, current_mi, generation, target_property)
        
        # Export the regenerated chain of title
        csv_path = tracker.export_chain_of_title(grantor_dir)
        print(f"Regenerated: {csv_path}")

if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python regenerate_chain.py <results_directory>")
        sys.exit(1)
    
    regenerate_chain_of_title(sys.argv[1])