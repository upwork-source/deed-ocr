#!/usr/bin/env python3
"""
Ownership Database Module

Manages two databases:
1. OWNERS - tracks what properties each owner has
2. PROPERTIES - tracks who owns each property

Updates after each Stage 3 run to maintain current ownership state.
"""

import json
import re
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
import logging

logger = logging.getLogger(__name__)


class OwnershipDatabase:
    """
    Manages owner and property databases with automatic sync from Stage 3 results.
    
    Features:
    - Track owners and their properties
    - Track properties and their owners
    - Automatic update detection and merging
    - Change logging and audit trail
    - Data validation and integrity checks
    """
    
    def __init__(self, db_dir: str = "./ownership_database"):
        """
        Initialize the ownership database.
        
        Args:
            db_dir: Directory to store database files
        """
        self.db_dir = Path(db_dir)
        self.db_dir.mkdir(parents=True, exist_ok=True)
        
        # Database file paths
        self.owners_db_path = self.db_dir / "owners.json"
        self.properties_db_path = self.db_dir / "properties.json"
        self.changelog_path = self.db_dir / "changelog.json"
        self.metadata_path = self.db_dir / "metadata.json"
        
        # Load databases
        self.owners_db = self._load_json(self.owners_db_path, {})
        self.properties_db = self._load_json(self.properties_db_path, {})
        self.changelog = self._load_json(self.changelog_path, [])
        self.metadata = self._load_json(self.metadata_path, {
            "total_owners": 0,
            "total_properties": 0,
            "last_sync": None,
            "total_syncs": 0
        })
    
    def _load_json(self, path: Path, default: Any) -> Any:
        """Load JSON file or return default if not exists."""
        if path.exists():
            try:
                with open(path, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Error loading {path}: {e}, using default")
                return default
        return default
    
    def _save_json(self, path: Path, data: Any):
        """Save data to JSON file."""
        with open(path, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    
    def _save_all(self):
        """Save all databases to disk."""
        self._save_json(self.owners_db_path, self.owners_db)
        self._save_json(self.properties_db_path, self.properties_db)
        self._save_json(self.changelog_path, self.changelog)
        self._save_json(self.metadata_path, self.metadata)
    
    def _normalize_name(self, name: str) -> str:
        """
        Normalize owner name for consistent storage and lookup.
        
        Args:
            name: Raw owner name
            
        Returns:
            Normalized name (uppercase, no extra spaces)
        """
        if not name:
            return ""
        
        # Remove trustee/estate/PR language for core name
        name = str(name).strip()
        
        # Remove common suffixes
        patterns_to_remove = [
            r',?\s+as\s+Trustee.*$',
            r',?\s+Trustee\s+of.*$',
            r',?\s+as\s+Personal\s+Representative.*$',
            r',?\s+Personal\s+Representative\s+of.*$',
            r',?\s+Estate\s+of.*$',
            r',?\s+deceased.*$',
        ]
        
        for pattern in patterns_to_remove:
            name = re.sub(pattern, '', name, flags=re.IGNORECASE)
        
        return name.strip().upper()
    
    def _create_property_key(self, township: str, range_val: str, section: str, aliquot: str = "") -> str:
        """
        Create standardized property key from TRS components.
        
        Args:
            township: Township (e.g., "5N")
            range_val: Range (e.g., "66W")
            section: Section (e.g., "23")
            aliquot: Aliquot part (e.g., "NW")
            
        Returns:
            Property key like "5N-66W-23-NW"
        """
        key = f"{township}-{range_val}-{section}"
        if aliquot:
            key += f"-{aliquot}"
        return key
    
    def _log_change(self, change_type: str, details: Dict[str, Any]):
        """
        Log a change to the changelog.
        
        Args:
            change_type: Type of change (e.g., "NEW_OWNER", "PERCENTAGE_UPDATED")
            details: Dictionary with change details
        """
        entry = {
            "timestamp": datetime.now().isoformat(),
            "change_type": change_type,
            "details": details
        }
        self.changelog.append(entry)
        logger.info(f"Change logged: {change_type} - {details}")
    
    def _parse_stage3_outputs(self, results_dir: Path) -> Tuple[List[Dict], Dict]:
        """
        Parse Stage 3 output files to extract ownership and property data.
        
        Args:
            results_dir: Path to Stage 3 results directory
            
        Returns:
            Tuple of (final_ownership list, property_info dict)
        """
        final_ownership = []
        property_info = {}
        
        # Look for combined results or individual grantor results
        combined_file = results_dir / "combined_final_results.json"
        
        if combined_file.exists():
            with open(combined_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Extract property info
            property_info = data.get("target_property", {})
            
            # Extract final ownership from all grantors
            grantor_results = data.get("individual_grantor_results", {})
            for grantor_name, grantor_data in grantor_results.items():
                # Look for AI analysis first
                ai_analysis = grantor_data.get("ai_ownership_analysis", {})
                if ai_analysis and "final_ownership" in ai_analysis:
                    final_ownership.extend(ai_analysis["final_ownership"])
                # Fallback to direct final_ownership
                elif "final_ownership" in grantor_data:
                    for owner in grantor_data["final_ownership"]:
                        # Convert format if needed
                        if "Owner" in owner:
                            final_ownership.append({
                                "name": owner["Owner"],
                                "final_percentage": str(owner.get("MI_Percentage", "0").replace("%", "")),
                                "Rec. No.": data.get("initial_data", {}).get("reception_number", ""),
                                "recording_date": ""
                            })
        
        # Also check for direct final_ownership_analysis.json files
        for analysis_file in results_dir.rglob("final_ownership_analysis.json"):
            with open(analysis_file, 'r', encoding='utf-8') as f:
                analysis = json.load(f)
            
            if "final_ownership" in analysis:
                final_ownership.extend(analysis["final_ownership"])
        
        return final_ownership, property_info
    
    def sync_from_stage3_results(self, results_dir: Path, run_id: str = None):
        """
        Main entry point: Sync databases after Stage 3 run.
        
        Args:
            results_dir: Path to Stage 3 results directory
            run_id: Optional identifier for this run
        """
        if run_id is None:
            run_id = f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        
        logger.info(f"Starting database sync from {results_dir} (run: {run_id})")
        
        # Parse Stage 3 outputs
        final_ownership, property_info = self._parse_stage3_outputs(results_dir)
        
        if not final_ownership:
            logger.warning(f"No final ownership data found in {results_dir}")
            return
        
        if not property_info:
            logger.warning(f"No property info found in {results_dir}")
            return
        
        # Create property key
        property_key = self._create_property_key(
            property_info.get("Township", ""),
            property_info.get("Range", ""),
            property_info.get("Section", ""),
            property_info.get("aliquot", "")
        )
        
        logger.info(f"Syncing property {property_key} with {len(final_ownership)} owners")
        
        # Update both databases
        self._update_owners_database(final_ownership, property_key, property_info, run_id)
        self._update_properties_database(final_ownership, property_key, property_info, run_id)
        
        # Update metadata
        self.metadata["total_owners"] = len(self.owners_db)
        self.metadata["total_properties"] = len(self.properties_db)
        self.metadata["last_sync"] = datetime.now().isoformat()
        self.metadata["total_syncs"] = self.metadata.get("total_syncs", 0) + 1
        
        # Save all changes
        self._save_all()
        
        logger.info(f"Database sync complete: {len(self.owners_db)} owners, {len(self.properties_db)} properties")
    
    def _update_owners_database(self, final_ownership: List[Dict], property_key: str, 
                               property_info: Dict, run_id: str):
        """Update the OWNERS database with new ownership data."""
        for owner_data in final_ownership:
            owner_name = owner_data.get("name", "")
            if not owner_name:
                continue
            
            normalized_name = self._normalize_name(owner_name)
            percentage_str = str(owner_data.get("final_percentage", "0"))
            percentage = float(percentage_str.replace("%", ""))
            evidence_doc = owner_data.get("Rec. No.", "")
            recording_date = owner_data.get("recording_date", "")
            
            # Find or create owner record
            if normalized_name not in self.owners_db:
                self.owners_db[normalized_name] = {
                    "owner_name": normalized_name,
                    "owner_name_raw": owner_name,
                    "properties": [],
                    "total_properties_owned": 0,
                    "date_created": datetime.now().isoformat(),
                    "last_updated": datetime.now().isoformat()
                }
                self._log_change("NEW_OWNER_CREATED", {
                    "owner_name": normalized_name,
                    "run_id": run_id
                })
            
            owner_record = self.owners_db[normalized_name]
            
            # Find existing property in owner's list
            existing_property = None
            for prop in owner_record["properties"]:
                if prop["property_id"] == property_key:
                    existing_property = prop
                    break
            
            if existing_property:
                # Property exists - check for updates
                old_percentage = existing_property["interest_percentage"]
                if abs(old_percentage - percentage) > 0.01:
                    # Percentage changed
                    existing_property["interest_percentage"] = percentage
                    existing_property["evidence_reception_number"] = evidence_doc
                    existing_property["evidence_recording_date"] = recording_date
                    existing_property["last_updated"] = datetime.now().isoformat()
                    existing_property["last_update_run_id"] = run_id
                    
                    self._log_change("OWNER_PERCENTAGE_UPDATED", {
                        "owner_name": normalized_name,
                        "property_id": property_key,
                        "old_percentage": old_percentage,
                        "new_percentage": percentage,
                        "run_id": run_id
                    })
                elif existing_property.get("evidence_reception_number", "") != evidence_doc:
                    # Newer evidence document
                    existing_property["evidence_reception_number"] = evidence_doc
                    existing_property["evidence_recording_date"] = recording_date
                    existing_property["last_updated"] = datetime.now().isoformat()
                    
                    self._log_change("OWNER_EVIDENCE_UPDATED", {
                        "owner_name": normalized_name,
                        "property_id": property_key,
                        "new_evidence": evidence_doc,
                        "run_id": run_id
                    })
            else:
                # New property for this owner
                new_property = {
                    "property_id": property_key,
                    "township": property_info.get("Township", ""),
                    "range": property_info.get("Range", ""),
                    "section": property_info.get("Section", ""),
                    "aliquot": property_info.get("aliquot", ""),
                    "interest_percentage": percentage,
                    "evidence_reception_number": evidence_doc,
                    "evidence_recording_date": recording_date,
                    "date_acquired": recording_date or datetime.now().isoformat(),
                    "last_updated": datetime.now().isoformat(),
                    "source_run_id": run_id
                }
                owner_record["properties"].append(new_property)
                owner_record["total_properties_owned"] = len(owner_record["properties"])
                
                self._log_change("NEW_PROPERTY_FOR_OWNER", {
                    "owner_name": normalized_name,
                    "property_id": property_key,
                    "percentage": percentage,
                    "run_id": run_id
                })
            
            # Update last modified
            owner_record["last_updated"] = datetime.now().isoformat()
    
    def _update_properties_database(self, final_ownership: List[Dict], property_key: str,
                                   property_info: Dict, run_id: str):
        """Update the PROPERTIES database with new ownership data."""
        
        # Find or create property record
        if property_key not in self.properties_db:
            self.properties_db[property_key] = {
                "property_id": property_key,
                "township": property_info.get("Township", ""),
                "range": property_info.get("Range", ""),
                "section": property_info.get("Section", ""),
                "aliquot": property_info.get("aliquot", ""),
                "county": property_info.get("County", ""),
                "current_owners": [],
                "total_ownership_accounted": 0.0,
                "date_created": datetime.now().isoformat(),
                "last_updated": datetime.now().isoformat(),
                "last_stage3_run_id": run_id
            }
            self._log_change("NEW_PROPERTY_CREATED", {
                "property_id": property_key,
                "run_id": run_id
            })
        
        property_record = self.properties_db[property_key]
        current_db_owners = property_record.get("current_owners", [])
        
        # Track which owners we've seen in this update
        updated_owners = set()
        
        for owner_data in final_ownership:
            owner_name = owner_data.get("name", "")
            if not owner_name:
                continue
            
            normalized_name = self._normalize_name(owner_name)
            percentage_str = str(owner_data.get("final_percentage", "0"))
            percentage = float(percentage_str.replace("%", ""))
            evidence_doc = owner_data.get("Rec. No.", "")
            recording_date = owner_data.get("recording_date", "")
            
            updated_owners.add(normalized_name)
            
            # Find existing owner in property's owner list
            existing_owner = None
            for owner in current_db_owners:
                if owner["owner_name"] == normalized_name:
                    existing_owner = owner
                    break
            
            if existing_owner:
                # Owner exists - check for percentage change
                old_percentage = existing_owner["interest_percentage"]
                if abs(old_percentage - percentage) > 0.01:
                    existing_owner["interest_percentage"] = percentage
                    existing_owner["evidence_reception_number"] = evidence_doc
                    existing_owner["evidence_recording_date"] = recording_date
                    existing_owner["last_updated"] = datetime.now().isoformat()
                    
                    self._log_change("PROPERTY_OWNER_PERCENTAGE_UPDATED", {
                        "property_id": property_key,
                        "owner_name": normalized_name,
                        "old_percentage": old_percentage,
                        "new_percentage": percentage,
                        "run_id": run_id
                    })
            else:
                # New owner for this property
                new_owner = {
                    "owner_name": normalized_name,
                    "owner_name_raw": owner_name,
                    "interest_percentage": percentage,
                    "evidence_reception_number": evidence_doc,
                    "evidence_recording_date": recording_date,
                    "date_acquired": recording_date or datetime.now().isoformat(),
                    "last_updated": datetime.now().isoformat()
                }
                current_db_owners.append(new_owner)
                
                self._log_change("NEW_OWNER_FOR_PROPERTY", {
                    "property_id": property_key,
                    "owner_name": normalized_name,
                    "percentage": percentage,
                    "run_id": run_id
                })
        
        # Remove owners who no longer own this property
        owners_to_remove = []
        for owner in current_db_owners:
            if owner["owner_name"] not in updated_owners:
                owners_to_remove.append(owner)
        
        for owner in owners_to_remove:
            current_db_owners.remove(owner)
            self._log_change("OWNER_REMOVED_FROM_PROPERTY", {
                "property_id": property_key,
                "owner_name": owner["owner_name"],
                "run_id": run_id
            })
        
        # Update property record
        property_record["current_owners"] = current_db_owners
        property_record["total_ownership_accounted"] = sum(
            o["interest_percentage"] for o in current_db_owners
        )
        property_record["last_updated"] = datetime.now().isoformat()
        property_record["last_stage3_run_id"] = run_id
        
        # Validate ownership sums to ~100%
        total = property_record["total_ownership_accounted"]
        if abs(total - 100.0) > 0.1:
            self._log_change("PROPERTY_OWNERSHIP_MISMATCH", {
                "property_id": property_key,
                "total_percentage": total,
                "expected": 100.0,
                "run_id": run_id
            })
            logger.warning(f"Property {property_key} ownership total: {total}% (expected 100%)")
    
    # Query methods
    
    def find_owner(self, owner_name: str) -> Optional[Dict]:
        """
        Find owner by name.
        
        Args:
            owner_name: Owner name (will be normalized)
            
        Returns:
            Owner record or None
        """
        normalized = self._normalize_name(owner_name)
        return self.owners_db.get(normalized)
    
    def find_property(self, property_key: str) -> Optional[Dict]:
        """
        Find property by key.
        
        Args:
            property_key: Property key (e.g., "5N-66W-23-NW")
            
        Returns:
            Property record or None
        """
        return self.properties_db.get(property_key)
    
    def get_properties_for_owner(self, owner_name: str) -> List[Dict]:
        """
        Get all properties owned by a person.
        
        Args:
            owner_name: Owner name
            
        Returns:
            List of property records
        """
        owner = self.find_owner(owner_name)
        return owner.get("properties", []) if owner else []
    
    def get_owners_for_property(self, property_key: str) -> List[Dict]:
        """
        Get all owners of a property.
        
        Args:
            property_key: Property key
            
        Returns:
            List of owner records
        """
        prop = self.find_property(property_key)
        return prop.get("current_owners", []) if prop else []
    
    def list_all_owners(self) -> List[str]:
        """Get list of all owner names."""
        return sorted(self.owners_db.keys())
    
    def list_all_properties(self) -> List[str]:
        """Get list of all property keys."""
        return sorted(self.properties_db.keys())
    
    def validate_databases(self) -> List[str]:
        """
        Check for data integrity issues.
        
        Returns:
            List of issue descriptions
        """
        issues = []
        
        # Check 1: Property ownership sums to 100%
        for prop_key, prop_data in self.properties_db.items():
            total = sum(o["interest_percentage"] for o in prop_data["current_owners"])
            if abs(total - 100.0) > 0.1:
                issues.append(
                    f"Property {prop_key}: ownership = {total:.2f}% (expected 100%)"
                )
        
        # Check 2: Owner-Property symmetry
        for owner_name, owner_data in self.owners_db.items():
            for prop in owner_data["properties"]:
                prop_key = prop["property_id"]
                prop_data = self.properties_db.get(prop_key)
                if not prop_data:
                    issues.append(
                        f"Owner {owner_name} references missing property {prop_key}"
                    )
                elif not any(o["owner_name"] == owner_name for o in prop_data["current_owners"]):
                    issues.append(
                        f"Property {prop_key} missing owner {owner_name} "
                        f"(owner claims {prop['interest_percentage']}%)"
                    )
        
        # Check 3: Property-Owner symmetry
        for prop_key, prop_data in self.properties_db.items():
            for owner in prop_data["current_owners"]:
                owner_name = owner["owner_name"]
                owner_data = self.owners_db.get(owner_name)
                if not owner_data:
                    issues.append(
                        f"Property {prop_key} references missing owner {owner_name}"
                    )
                elif not any(p["property_id"] == prop_key for p in owner_data.get("properties", [])):
                    issues.append(
                        f"Owner {owner_name} missing property {prop_key} "
                        f"(property claims owner has {owner['interest_percentage']}%)"
                    )
        
        return issues
    
    def get_stats(self) -> Dict[str, Any]:
        """Get database statistics."""
        return {
            "total_owners": len(self.owners_db),
            "total_properties": len(self.properties_db),
            "total_changes": len(self.changelog),
            "last_sync": self.metadata.get("last_sync"),
            "total_syncs": self.metadata.get("total_syncs", 0),
            "database_location": str(self.db_dir)
        }
    
    def export_owner_report(self, owner_name: str, output_path: str):
        """
        Export detailed report for an owner.
        
        Args:
            owner_name: Owner name
            output_path: Path for output CSV file
        """
        import csv
        
        owner = self.find_owner(owner_name)
        if not owner:
            logger.warning(f"Owner not found: {owner_name}")
            return
        
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([
                "Owner Name", "Property ID", "Township", "Range", "Section", 
                "Aliquot", "Interest %", "Evidence Reception #", "Recording Date", 
                "Date Acquired"
            ])
            
            for prop in owner["properties"]:
                writer.writerow([
                    owner["owner_name"],
                    prop["property_id"],
                    prop["township"],
                    prop["range"],
                    prop["section"],
                    prop["aliquot"],
                    f"{prop['interest_percentage']:.2f}%",
                    prop["evidence_reception_number"],
                    prop["evidence_recording_date"],
                    prop["date_acquired"]
                ])
        
        logger.info(f"Owner report exported: {output_path}")
    
    def export_property_report(self, property_key: str, output_path: str):
        """
        Export detailed report for a property.
        
        Args:
            property_key: Property key
            output_path: Path for output CSV file
        """
        import csv
        
        prop = self.find_property(property_key)
        if not prop:
            logger.warning(f"Property not found: {property_key}")
            return
        
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.writer(f)
            writer.writerow([
                "Property ID", "Owner Name", "Interest %", "Evidence Reception #",
                "Recording Date", "Date Acquired"
            ])
            
            for owner in prop["current_owners"]:
                writer.writerow([
                    property_key,
                    owner["owner_name"],
                    f"{owner['interest_percentage']:.2f}%",
                    owner["evidence_reception_number"],
                    owner["evidence_recording_date"],
                    owner["date_acquired"]
                ])
        
        logger.info(f"Property report exported: {output_path}")

