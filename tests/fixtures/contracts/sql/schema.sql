-- Items for sale.
CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE INDEX items_name ON items (name);
CREATE VIEW item_names AS SELECT name FROM items;
CREATE PROCEDURE clear_items() BEGIN DELETE FROM items; END;
