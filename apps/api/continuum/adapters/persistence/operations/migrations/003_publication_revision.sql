ALTER TABLE organizations ADD COLUMN publication_revision INTEGER NOT NULL DEFAULT 0;

CREATE TRIGGER orbit_record_insert_revision AFTER INSERT ON records
BEGIN
 UPDATE organizations SET publication_revision = publication_revision + 1
 WHERE id = NEW.organization_id;
END;

CREATE TRIGGER orbit_record_update_revision AFTER UPDATE ON records
BEGIN
 UPDATE organizations SET publication_revision = publication_revision + 1
 WHERE id = NEW.organization_id;
END;

CREATE TRIGGER orbit_record_delete_revision AFTER DELETE ON records
BEGIN
 UPDATE organizations SET publication_revision = publication_revision + 1
 WHERE id = OLD.organization_id;
END;
