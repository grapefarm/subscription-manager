using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace SubscriptionManager.Infrastructure.Migrations
{
    /// <inheritdoc />
    public partial class NormalizeParsedReceiptsSnakeCase : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropPrimaryKey(
                name: "PK_ParsedReceipts",
                table: "ParsedReceipts");

            migrationBuilder.RenameTable(
                name: "ParsedReceipts",
                newName: "parsed_receipts");

            migrationBuilder.RenameColumn(
                name: "Status",
                table: "parsed_receipts",
                newName: "status");

            migrationBuilder.RenameColumn(
                name: "Provider",
                table: "parsed_receipts",
                newName: "provider");

            migrationBuilder.RenameColumn(
                name: "Currency",
                table: "parsed_receipts",
                newName: "currency");

            migrationBuilder.RenameColumn(
                name: "Amount",
                table: "parsed_receipts",
                newName: "amount");

            migrationBuilder.RenameColumn(
                name: "Id",
                table: "parsed_receipts",
                newName: "id");

            migrationBuilder.RenameColumn(
                name: "UserId",
                table: "parsed_receipts",
                newName: "user_id");

            migrationBuilder.RenameColumn(
                name: "RawSnippet",
                table: "parsed_receipts",
                newName: "raw_snippet");

            migrationBuilder.RenameColumn(
                name: "NextBillingDate",
                table: "parsed_receipts",
                newName: "next_billing_date");

            migrationBuilder.RenameColumn(
                name: "ItemName",
                table: "parsed_receipts",
                newName: "item_name");

            migrationBuilder.RenameColumn(
                name: "GmailMessageId",
                table: "parsed_receipts",
                newName: "gmail_message_id");

            migrationBuilder.RenameColumn(
                name: "CreatedAt",
                table: "parsed_receipts",
                newName: "created_at");

            migrationBuilder.RenameColumn(
                name: "BillingDate",
                table: "parsed_receipts",
                newName: "billing_date");

            migrationBuilder.RenameIndex(
                name: "IX_ParsedReceipts_UserId_Status",
                table: "parsed_receipts",
                newName: "IX_parsed_receipts_user_id_status");

            migrationBuilder.RenameIndex(
                name: "IX_ParsedReceipts_UserId_GmailMessageId_ItemName",
                table: "parsed_receipts",
                newName: "IX_parsed_receipts_user_id_gmail_message_id_item_name");

            migrationBuilder.AddColumn<string>(
                name: "category",
                table: "parsed_receipts",
                type: "character varying(32)",
                maxLength: 32,
                nullable: false,
                defaultValue: "其他");

            migrationBuilder.AddColumn<string>(
                name: "cycle",
                table: "parsed_receipts",
                type: "character varying(20)",
                maxLength: 20,
                nullable: false,
                defaultValue: "monthly");

            migrationBuilder.AddPrimaryKey(
                name: "PK_parsed_receipts",
                table: "parsed_receipts",
                column: "id");

            migrationBuilder.Sql("UPDATE parsed_receipts SET status = LOWER(status);");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropPrimaryKey(
                name: "PK_parsed_receipts",
                table: "parsed_receipts");

            migrationBuilder.DropColumn(
                name: "category",
                table: "parsed_receipts");

            migrationBuilder.DropColumn(
                name: "cycle",
                table: "parsed_receipts");

            migrationBuilder.RenameTable(
                name: "parsed_receipts",
                newName: "ParsedReceipts");

            migrationBuilder.RenameColumn(
                name: "status",
                table: "ParsedReceipts",
                newName: "Status");

            migrationBuilder.RenameColumn(
                name: "provider",
                table: "ParsedReceipts",
                newName: "Provider");

            migrationBuilder.RenameColumn(
                name: "currency",
                table: "ParsedReceipts",
                newName: "Currency");

            migrationBuilder.RenameColumn(
                name: "amount",
                table: "ParsedReceipts",
                newName: "Amount");

            migrationBuilder.RenameColumn(
                name: "id",
                table: "ParsedReceipts",
                newName: "Id");

            migrationBuilder.RenameColumn(
                name: "user_id",
                table: "ParsedReceipts",
                newName: "UserId");

            migrationBuilder.RenameColumn(
                name: "raw_snippet",
                table: "ParsedReceipts",
                newName: "RawSnippet");

            migrationBuilder.RenameColumn(
                name: "next_billing_date",
                table: "ParsedReceipts",
                newName: "NextBillingDate");

            migrationBuilder.RenameColumn(
                name: "item_name",
                table: "ParsedReceipts",
                newName: "ItemName");

            migrationBuilder.RenameColumn(
                name: "gmail_message_id",
                table: "ParsedReceipts",
                newName: "GmailMessageId");

            migrationBuilder.RenameColumn(
                name: "created_at",
                table: "ParsedReceipts",
                newName: "CreatedAt");

            migrationBuilder.RenameColumn(
                name: "billing_date",
                table: "ParsedReceipts",
                newName: "BillingDate");

            migrationBuilder.RenameIndex(
                name: "IX_parsed_receipts_user_id_status",
                table: "ParsedReceipts",
                newName: "IX_ParsedReceipts_UserId_Status");

            migrationBuilder.RenameIndex(
                name: "IX_parsed_receipts_user_id_gmail_message_id_item_name",
                table: "ParsedReceipts",
                newName: "IX_ParsedReceipts_UserId_GmailMessageId_ItemName");

            migrationBuilder.AddPrimaryKey(
                name: "PK_ParsedReceipts",
                table: "ParsedReceipts",
                column: "Id");
        }
    }
}
