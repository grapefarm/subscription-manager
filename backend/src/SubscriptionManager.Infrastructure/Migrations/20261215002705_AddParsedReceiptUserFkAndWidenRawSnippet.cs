using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace SubscriptionManager.Infrastructure.Migrations
{
    /// <inheritdoc />
    public partial class AddParsedReceiptUserFkAndWidenRawSnippet : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AlterColumn<string>(
                name: "raw_snippet",
                table: "parsed_receipts",
                type: "character varying(1000)",
                maxLength: 1000,
                nullable: false,
                oldClrType: typeof(string),
                oldType: "character varying(500)",
                oldMaxLength: 500);

            migrationBuilder.Sql(
                """
                DO $$
                DECLARE
                    deleted_count integer;
                BEGIN
                    DELETE FROM parsed_receipts r
                    WHERE NOT EXISTS (
                        SELECT 1 FROM "AspNetUsers" u WHERE u."Id" = r.user_id
                    );
                    GET DIAGNOSTICS deleted_count = ROW_COUNT;
                    RAISE WARNING 'Cleaned % orphan parsed_receipts row(s) before adding user_id FK', deleted_count;
                END $$;
                """);

            migrationBuilder.AddForeignKey(
                name: "FK_parsed_receipts_AspNetUsers_user_id",
                table: "parsed_receipts",
                column: "user_id",
                principalTable: "AspNetUsers",
                principalColumn: "Id",
                onDelete: ReferentialAction.Cascade);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropForeignKey(
                name: "FK_parsed_receipts_AspNetUsers_user_id",
                table: "parsed_receipts");

            migrationBuilder.AlterColumn<string>(
                name: "raw_snippet",
                table: "parsed_receipts",
                type: "character varying(500)",
                maxLength: 500,
                nullable: false,
                oldClrType: typeof(string),
                oldType: "character varying(1000)",
                oldMaxLength: 1000);
        }
    }
}
