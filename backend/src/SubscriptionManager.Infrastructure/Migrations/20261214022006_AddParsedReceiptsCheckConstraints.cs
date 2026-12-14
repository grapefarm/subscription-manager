using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace SubscriptionManager.Infrastructure.Migrations
{
    /// <inheritdoc />
    public partial class AddParsedReceiptsCheckConstraints : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddCheckConstraint(
                name: "CK_parsed_receipts_cycle",
                table: "parsed_receipts",
                sql: "cycle IN ('monthly','quarterly','yearly')");

            migrationBuilder.AddCheckConstraint(
                name: "CK_parsed_receipts_status",
                table: "parsed_receipts",
                sql: "status IN ('pending','confirmed','dismissed')");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropCheckConstraint(
                name: "CK_parsed_receipts_cycle",
                table: "parsed_receipts");

            migrationBuilder.DropCheckConstraint(
                name: "CK_parsed_receipts_status",
                table: "parsed_receipts");
        }
    }
}
