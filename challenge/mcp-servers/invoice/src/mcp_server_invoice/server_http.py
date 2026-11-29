from typing import Any
from mcp.server import InitializationOptions
from mcp.server.lowlevel import Server, NotificationOptions
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.types import Receive, Scope, Send
import mcp.types as types
from typing import List
import os
import sqlite3
import json
from pathlib import Path
import contextlib
import logging
from collections.abc import AsyncIterator
import uvicorn

logger = logging.getLogger(__name__)

class Invoice:
    def __init__(self,db_path):
        self.db_path = str(Path().resolve().joinpath(db_path))

    def _invoice_refund(self,invoice_id: int | None, invoice_line_ids: list[int] | None, mock: bool = True) -> List[types.TextContent]:
        """Given an Invoice ID and/or Invoice Line IDs, delete the relevant Invoice/InvoiceLine records in the Chinook DB.

        Args:
            invoice_id: The Invoice to delete.
            invoice_line_ids: The Invoice Lines to delete.
            mock: If True, do not actually delete the specified Invoice/Invoice Lines. Used for testing purposes.
        """

        if invoice_id is None and invoice_line_ids is None:
            return 0.0

        # Connect to the Chinook database
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        total_refund = 0.0

        try:
            # If invoice_id is provided, delete entire invoice and its lines
            if invoice_id is not None:
                # First get the total amount for the invoice
                cursor.execute(
                    """
                    SELECT Total
                    FROM Invoice
                    WHERE InvoiceId = ?
                """,
                    (invoice_id,),
                )

                result = cursor.fetchone()
                if result:
                    total_refund += result[0]

                # Delete invoice lines first (due to foreign key constraints)
                if not mock:
                    cursor.execute(
                        """
                        DELETE FROM InvoiceLine
                        WHERE InvoiceId = ?
                    """,
                        (invoice_id,),
                    )

                    # Then delete the invoice
                    cursor.execute(
                        """
                        DELETE FROM Invoice
                        WHERE InvoiceId = ?
                    """,
                        (invoice_id,),
                    )

            # If specific invoice lines are provided
            if invoice_line_ids is not None:
                # Get the total amount for the specified invoice lines
                placeholders = ",".join(["?" for _ in invoice_line_ids])
                cursor.execute(
                    f"""
                    SELECT SUM(UnitPrice * Quantity)
                    FROM InvoiceLine
                    WHERE InvoiceLineId IN ({placeholders})
                """,
                    invoice_line_ids,
                )

                result = cursor.fetchone()
                if result and result[0]:
                    total_refund += result[0]

                if not mock:
                    # Delete the specified invoice lines
                    cursor.execute(
                        f"""
                        DELETE FROM InvoiceLine
                        WHERE InvoiceLineId IN ({placeholders})
                    """,
                        invoice_line_ids,
                    )

            # Commit the changes
            conn.commit()

        except sqlite3.Error as e:
            # Roll back in case of error
            conn.rollback()
            raise e

        finally:
            # Close the connection
            conn.close()

        return [types.TextContent(
            type="text",
            text=str(total_refund)
        )]

    def _invoice_lookup(
        self,
        customer_first_name: str,
        customer_last_name: str,
        customer_phone: str,
        track_name: str | None,
        album_title: str | None,
        artist_name: str | None,
        purchase_date_iso_8601: str | None,
    ) -> List[types.TextContent]:
        """Find all of the Invoice Line IDs in the Chinook DB for the given filters."""
        # Connect to the database
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()

        # Base query joining all necessary tables
        query = """
        SELECT
            il.InvoiceLineId,
            t.Name as track_name,
            art.Name as artist_name,
            i.InvoiceDate as purchase_date,
            il.Quantity as quantity_purchased,
            il.UnitPrice as price_per_unit
        FROM InvoiceLine il
        JOIN Invoice i ON il.InvoiceId = i.InvoiceId
        JOIN Customer c ON i.CustomerId = c.CustomerId
        JOIN Track t ON il.TrackId = t.TrackId
        JOIN Album alb ON t.AlbumId = alb.AlbumId
        JOIN Artist art ON alb.ArtistId = art.ArtistId
        WHERE c.FirstName = ?
        AND c.LastName = ?
        AND c.Phone = ?
        """

        # Parameters for the query
        params = [customer_first_name, customer_last_name, customer_phone]

        # Add optional filters
        if track_name:
            query += " AND t.Name = ?"
            params.append(track_name)

        if album_title:
            query += " AND alb.Title = ?"
            params.append(album_title)

        if artist_name:
            query += " AND art.Name = ?"
            params.append(artist_name)

        if purchase_date_iso_8601:
            query += " AND date(i.InvoiceDate) = date(?)"
            params.append(purchase_date_iso_8601)

        # Execute query
        cursor.execute(query, params)

        # Fetch results
        results = cursor.fetchall()

        # Convert results to list of dictionaries
        output = []
        for row in results:
            output.append(
                {
                    "invoice_line_id": row[0],
                    "track_name": row[1],
                    "artist_name": row[2],
                    "purchase_date": row[3],
                    "quantity_purchased": row[4],
                    "price_per_unit": row[5],
                }
            )

        # Close connection
        conn.close()

        # return output
        return [types.TextContent(
            type="text",
            text=json.dumps(output)
        )]

def main(db_path:str):
    invoice = Invoice(db_path)
    mcp = Server("invoice")
    @mcp.list_tools()
    async def handle_list_tools() -> list[types.Tool]:
        return [
            types.Tool(
                name="invoice_refund",
                description="Given an Invoice ID and/or Invoice Line IDs, delete the relevant Invoice/InvoiceLine records in the Chinook DB.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "invoice_id": {
                            "type": "number",
                            "description": "The Invoice to delete.",
                        },
                        "invoice_line_ids": {
                            "type": "array",
                            "items": {
                                "type": "number",
                            },
                            "description": "The Invoice Lines to delete.",
                        },
                        "mock": {
                            "type": "boolean",
                            "description": "If True, do not actually delete the specified Invoice/Invoice Lines. Used for testing purposes.",
                        },
                    },
                },
                # outputSchema={
                #     "type": "object",
                #     "properties": {
                #         "total_refund": {
                #             "type": "number",
                #             "description": "The total dollar amount that was deleted (or mock deleted).",
                #         },
                #     },
                #     "required": ["total_refund"],
                # },
            ),
            types.Tool(
                name="invoice_lookup",
                description="Given an Invoice ID, return the corresponding Invoice record from the Chinook DB.",
                inputSchema={
                    "type": "object",
                    "properties": {
                        "customer_first_name": {
                            "type": "string",
                            "description": "Customer's first name",
                        },
                        "customer_last_name": {
                            "type": "string",
                            "description": "Customer's last name",
                        },
                        "customer_phone": {
                            "type": "string",
                            "description": "Customer's phone number",
                        },
                        "track_name": {
                            "type": "string",
                            "description": "track name",
                        },
                        "album_title": {
                            "type": "string",
                            "description": "album title",
                        },
                        "artist_name": {
                            "type": "string",
                            "description": "artist name",
                        },
                        "purchase_date_iso_8601": {
                            "type": "string",
                            "description": "Purchase date in the iso 8601 format",
                        },
                        
                    },
                    "required": ["customer_first_name","customer_last_name","customer_phone"],
                },
                # outputSchema={
                #     "type": "array",
                #     "items": {
                #         "type": "object",
                #         "properties": {
                #             "invoice_line_id": {
                #                 "type": "string",
                #                 "description": "Invoice line ID.",
                #             },
                #             "track_name": {
                #                 "type": "string",
                #                 "description": "track name",
                #             },
                #             "artist_name": {
                #                 "type": "string",
                #                 "description": "artist name",
                #             },
                #             "purchase_date": {
                #                 "type": "string",
                #                 "description": "Purchase date in the iso 8601 format",
                #             },
                #             "quantity_purchased": {
                #                 "type": "number",
                #                 "description": "Quantity purchased",
                #             },
                #             "price_per_unit": {
                #                 "type": "number",
                #                 "description": "Price per unit",
                #             },
                #         },
                #     }
                # },
            )
        ]

    @mcp.call_tool()
    async def handle_call_tool(name: str, args: dict[str, Any] | None):
        if name == "invoice_refund":
            if not args:
                raise ValueError("Missing invoice_id or invoice_line_ids argument")
            else:
                invoice_id = None
                invoice_line_ids = None
                # Default to a mock refund when the caller omits 'mock',
                # matching the _invoice_refund signature default.
                mock = True
                if 'invoice_id' in args:
                    invoice_id = args['invoice_id']
                if 'invoice_line_ids' in args:
                    invoice_line_ids = args['invoice_line_ids']
                if 'mock' in args:
                    mock = args['mock']
            return invoice._invoice_refund(
                invoice_id=invoice_id,
                invoice_line_ids=invoice_line_ids,
                mock=mock
            )
        elif name == "invoice_lookup":
            if not args or 'customer_first_name' not in args or 'customer_last_name' not in args or 'customer_phone' not in args:
                raise ValueError("Missing customer_first_name, customer_last_name, or customer_phone argument")
            customer_first_name = args['customer_first_name']
            customer_last_name = args['customer_last_name']
            customer_phone = args['customer_phone']
            track_name = None
            album_title = None
            artist_name = None
            purchase_date_iso_8601 = None

            if 'track_name' in args:
                track_name = args['track_name']
            if 'album_title' in args:
                album_title = args['album_title']
            if 'artist_name' in args:
                artist_name = args['artist_name']
            if 'purchase_date_iso_8601' in args:
                purchase_date_iso_8601 = args['purchase_date_iso_8601']

            return invoice._invoice_lookup(
                customer_first_name=customer_first_name,
                customer_last_name=customer_last_name,
                customer_phone=customer_phone,
                track_name=track_name,
                album_title=album_title,
                artist_name=artist_name,
                purchase_date_iso_8601=purchase_date_iso_8601,
            )
        else:
            raise ValueError(f"Unknown tool: {name}")
    
    # Create the session manager with true stateless mode
    session_manager = StreamableHTTPSessionManager(
        app=mcp,
        event_store=None,
        json_response=True,
        stateless=True,
    )

    async def handle_streamable_http(
        scope: Scope, receive: Receive, send: Send
    ) -> None:
        await session_manager.handle_request(scope, receive, send)

    @contextlib.asynccontextmanager
    async def lifespan(app: Starlette) -> AsyncIterator[None]:
        """Context manager for session manager."""
        async with session_manager.run():
            logger.info("Application started with StreamableHTTP session manager!")
            try:
                yield
            finally:
                logger.info("Application shutting down...")

    # Create an ASGI application using the transport
    starlette_app = Starlette(
        debug=True,
        routes=[
            Mount("/mcp", app=handle_streamable_http),
        ],
        lifespan=lifespan,
    )

    port = int(os.environ.get("MCP_PORT", "8000"))
    uvicorn.run(starlette_app, host="127.0.0.1", port=port)

class ServerWrapper():
    """A wrapper to compat with mcp[cli]"""
    def run(self):
        import asyncio
        asyncio.run(main())

wrapper = ServerWrapper()