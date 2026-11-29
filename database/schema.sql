/* ShelfIQ additions. Existing products and inventory_batches tables are not altered.
   The FastAPI startup hook creates these tables automatically when missing. */
IF OBJECT_ID(N'dbo.sales_history', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.sales_history (
        sale_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        batch_id INT NOT NULL,
        product_id INT NOT NULL,
        quantity_sold INT NOT NULL CHECK (quantity_sold > 0),
        unit_selling_price FLOAT NOT NULL,
        total_amount FLOAT NOT NULL,
        sold_at DATETIME2 NOT NULL CONSTRAINT DF_sales_history_sold_at DEFAULT SYSDATETIME(),
        CONSTRAINT FK_sales_history_batch FOREIGN KEY (batch_id) REFERENCES dbo.inventory_batches(batch_id),
        CONSTRAINT FK_sales_history_product FOREIGN KEY (product_id) REFERENCES dbo.products(product_id)
    );
    CREATE INDEX IX_sales_history_sold_at ON dbo.sales_history(sold_at);
END;

IF OBJECT_ID(N'dbo.waste_records', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.waste_records (
        waste_id INT IDENTITY(1,1) NOT NULL PRIMARY KEY,
        batch_id INT NOT NULL,
        product_id INT NOT NULL,
        quantity_wasted INT NOT NULL CHECK (quantity_wasted > 0),
        reason NVARCHAR(250) NOT NULL,
        unit_cost FLOAT NOT NULL,
        total_cost FLOAT NOT NULL,
        recorded_at DATETIME2 NOT NULL CONSTRAINT DF_waste_records_recorded_at DEFAULT SYSDATETIME(),
        CONSTRAINT FK_waste_records_batch FOREIGN KEY (batch_id) REFERENCES dbo.inventory_batches(batch_id),
        CONSTRAINT FK_waste_records_product FOREIGN KEY (product_id) REFERENCES dbo.products(product_id)
    );
    CREATE INDEX IX_waste_records_recorded_at ON dbo.waste_records(recorded_at);
END;
