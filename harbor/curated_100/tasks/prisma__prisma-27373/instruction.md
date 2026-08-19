# prisma__prisma-27373


Add driver adapter support for Microsoft SQL Server (mssql package)

Currently, Prisma ORM supports driver adapters for PostgreSQL, MySQL, and SQLite databases, but there's no driver adapter available for Microsoft SQL Server using the popular `mssql` npm package.

Many users working with SQL Server databases in JavaScript/TypeScript environments prefer using the `mssql` driver directly rather than going through Prisma's query engine, especially in serverless environments or when they need more control over connection pooling and configuration.

**Use case:**
- Serverless applications that need to connect to Azure SQL Database
- Applications that require custom connection configurations for SQL Server
- Teams that want to use the `mssql` package's advanced features while still benefiting from Prisma's type safety

**Expected behavior:**
Users should be able to use a driver adapter like `@prisma/adapter-mssql` similar to how they can use `@prisma/adapter-pg` for PostgreSQL:

```typescript
import { PrismaMssql } from '@prisma/adapter-mssql'
import { PrismaClient } from '@prisma/client'

const config = {
  server: 'localhost',
  database: 'mydb',
  user: 'sa',
  password: 'mypassword',
  options: {
    encrypt: true,
    trustServerCertificate: true
  }
}

const adapter = new PrismaMssql(config)
const prisma = new PrismaClient({ adapter })
```

**Current workaround:**
Currently, users have to use Prisma's built-in SQL Server support which goes through the query engine, which may not be suitable for all use cases.

This would complete the driver adapter ecosystem by supporting all major database systems that Prisma already supports.
