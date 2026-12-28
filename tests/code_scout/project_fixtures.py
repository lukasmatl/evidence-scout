"""Generate disposable Scout target projects at their original relative paths."""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"

TYPESCRIPT_MONOREPO_FILES = {
    "apps/api/package.json": """\
{
  "name": "@code-scout-fixtures/api",
  "private": true,
  "scripts": {
    "build": "nest build",
    "start": "nest start"
  },
  "dependencies": {
    "@nestjs/common": "^11.0.0",
    "@nestjs/core": "^11.0.0",
    "reflect-metadata": "^0.2.2",
    "rxjs": "^7.8.0"
  },
  "devDependencies": {
    "typescript": "^5.8.0"
  }
}
""",
    "apps/web/package.json": """\
{
  "name": "@code-scout-fixtures/web",
  "private": true,
  "scripts": {
    "build": "next build",
    "dev": "next dev",
    "lint": "next lint"
  },
  "dependencies": {
    "next": "^15.0.0",
    "react": "^19.0.0",
    "react-dom": "^19.0.0"
  },
  "devDependencies": {
    "typescript": "^5.8.0"
  }
}
""",
    "package.json": """\
{
  "name": "@code-scout-fixtures/sample-monorepo",
  "private": true,
  "workspaces": [
    "apps/*"
  ],
  "scripts": {
    "build": "turbo build",
    "test": "turbo test",
    "lint": "turbo lint"
  },
  "devDependencies": {
    "turbo": "^2.5.0",
    "typescript": "^5.8.0"
  }
}
""",
    "tsconfig.json": """\
{
  "compilerOptions": {
    "module": "esnext",
    "moduleResolution": "bundler",
    "target": "es2022",
    "strict": true
  }
}
""",
    "turbo.json": """\
{
  "tasks": {
    "build": {
      "dependsOn": [
        "^build"
      ],
      "outputs": [
        "dist/**",
        ".next/**"
      ]
    },
    "lint": {},
    "test": {}
  }
}
""",
    "apps/api/src/users/users.controller.ts": """\
import { Controller, Get, Param } from '@nestjs/common';
import { UsersService } from './users.service';

@Controller('users')
export class UsersController {
  constructor(private readonly usersService: UsersService) {}

  @Get()
  listUsers() {
    return this.usersService.findAll();
  }

  @Get(':id')
  getUser(@Param('id') id: string) {
    return this.usersService.findOne(id);
  }
}
""",
    "apps/api/src/users/users.module.ts": """\
import { Module } from '@nestjs/common';
import { UsersController } from './users.controller';
import { UsersService } from './users.service';

@Module({
  controllers: [UsersController],
  providers: [UsersService],
  exports: [UsersService],
})
export class UsersModule {}
""",
    "apps/api/src/users/users.service.ts": """\
import { Injectable } from '@nestjs/common';

export interface UserDto {
  id: string;
  email: string;
}

@Injectable()
export class UsersService {
  findAll(): UserDto[] {
    return [
      {
        id: 'usr_001',
        email: 'admin@example.test',
      },
    ];
  }

  findOne(id: string): UserDto {
    return {
      id,
      email: `${id}@example.test`,
    };
  }
}
""",
    "apps/web/app/api/users/route.ts": """\
export async function GET() {
  return Response.json([
    {
      id: 'usr_001',
      email: 'admin@example.test',
    },
  ]);
}
""",
    "apps/web/app/users/page.tsx": """\
export default function UsersPage() {
  return (
    <main>
      <h1>Users</h1>
      <p>Sample page used by code-scout Next.js app router extraction tests.</p>
    </main>
  );
}
""",
}

OKF_EXPORT_GAPS_FILES = {
    "frontend/package.json": """\
{
  "name": "@fixture/web",
  "private": true,
  "type": "module",
  "scripts": {
    "build": "tsc --noEmit"
  },
  "dependencies": {
    "@tanstack/react-query": "5.51.1"
  },
  "devDependencies": {
    "typescript": "5.5.4"
  }
}
""",
    "package.json": """\
{
  "name": "okf-export-gaps",
  "private": true,
  "workspaces": [
    "frontend"
  ],
  "scripts": {
    "build": "npm --workspace frontend run build"
  },
  "devDependencies": {
    "typescript": "5.5.4"
  }
}
""",
    "frontend/src/api/flightPlans.ts": """\
export type OptimizeFlightPlanRequest = {
  aircraftId: string;
  origin: string;
  destination: string;
};

export type OptimizeFlightPlanResponse = {
  flightPlanId: string;
  estimatedMinutes: number;
};

export async function optimizeFlightPlan(
  request: OptimizeFlightPlanRequest,
): Promise<OptimizeFlightPlanResponse> {
  const response = await fetch("/api/flight-plans/optimize", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(request),
  });

  if (!response.ok) {
    throw new Error("Flight plan optimization failed");
  }

  return response.json() as Promise<OptimizeFlightPlanResponse>;
}
""",
}


def materialize_project(name: str, destination: Path) -> Path:
    """Copy static inputs and generate sources and manifests in a new directory."""
    files = {
        "typescript-monorepo": TYPESCRIPT_MONOREPO_FILES,
        "okf-export-gaps": OKF_EXPORT_GAPS_FILES,
    }[name]
    shutil.copytree(
        FIXTURES / name,
        destination,
        ignore=shutil.ignore_patterns(
            ".code-scout",
            ".evidence-scout",
            "__pycache__",
            ".DS_Store",
        ),
    )
    for relative_path, content in files.items():
        path = destination / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return destination


def typescript_monorepo(destination: Path, *, configured: bool = False) -> Path:
    materialize_project("typescript-monorepo", destination)
    if configured:
        config = destination / ".evidence-scout/code-scout/config.yaml"
        config.parent.mkdir(parents=True)
        config.write_text(
            """workspace:
  id: sample-typescript-monorepo
  name: Sample TypeScript Monorepo
repositories:
  - id: sample
    path: .
    name: sample-monorepo
""",
            encoding="utf-8",
        )
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", choices=("typescript-monorepo", "okf-export-gaps"))
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    materialize_project(args.project, args.destination)


if __name__ == "__main__":
    main()
