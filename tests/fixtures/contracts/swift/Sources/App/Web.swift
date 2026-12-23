import Vapor

func routes(_ app: Application) throws {
    let users = app.grouped("users")
    users.get(use: { req in "list" })
    users.get(":id") { req in "one" }
    users.post { req in "create" }
}
