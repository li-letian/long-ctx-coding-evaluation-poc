/**
 * Long-Context Coding Evaluation — Gemini CLI Behavioral Eval Integration
 *
 * Demonstrates how benchmark instances from the long-context dataset can be
 * integrated into the Gemini CLI's existing Vitest eval framework. Each test
 * clones a workspace simulating a multi-file codebase and verifies that the
 * agent navigates, understands, and modifies the correct files.
 *
 * This file would live at gemini-cli/evals/long-context-benchmark.eval.ts
 * and uses the standard evalTest / test-helper.ts harness.
 */

import { describe, expect } from 'vitest';
import { evalTest } from './test-helper.js';

describe('Long-context benchmark', () => {
  /**
   * Sample task: Cross-file bug fix in a Flask-like Python web framework.
   * The agent must trace a session handling bug across session interface,
   * request context, and application modules — requiring understanding of
   * the interaction between multiple components.
   *
   * This demonstrates the "agentic" evaluation mode where the agent uses
   * its full tool suite (read, grep, edit, shell) to navigate and fix.
   */
  evalTest('USUALLY_PASSES', {
    name: 'should fix cross-file session bug requiring multi-module understanding',
    files: {
      // Simulated Flask-like codebase with a session concurrency bug
      'src/sessions.py': `"""Session interface for the web framework."""
import hashlib
import json
from typing import Any

class SessionInterface:
    """Base class for session implementations."""

    def open_session(self, app: Any, request: Any) -> dict | None:
        raise NotImplementedError

    def save_session(self, app: Any, session: dict, response: Any) -> None:
        raise NotImplementedError

    def make_null_session(self, app: Any) -> dict:
        return {}

class SecureCookieSessionInterface(SessionInterface):
    """Session interface using signed cookies."""

    def __init__(self, secret_key: str = "dev"):
        self.secret_key = secret_key

    def get_signing_serializer(self, app: Any) -> Any:
        if not self.secret_key:
            return None
        return {"key": self.secret_key}

    def open_session(self, app: Any, request: Any) -> dict | None:
        s = self.get_signing_serializer(app)
        if s is None:
            return None
        cookie = request.get("cookie", "")
        if not cookie:
            return {}
        try:
            data = json.loads(cookie)
            return data
        except (json.JSONDecodeError, ValueError):
            return {}

    def save_session(self, app: Any, session: dict, response: Any) -> None:
        response["Set-Cookie"] = json.dumps(session)
`,
      'src/ctx.py': `"""Request context management."""
from src.sessions import SessionInterface

class RequestContext:
    """Binds a request to the application for the duration of handling."""

    def __init__(self, app: object, request: dict):
        self.app = app
        self.request = request
        self.session: dict | None = None

    def push(self) -> None:
        """Push the context, opening a session."""
        # BUG: Does not handle None session from open_session
        self.session = self.app.session_interface.open_session(self.app, self.request)

    def pop(self) -> None:
        """Pop the context, saving the session."""
        if self.session is not None:
            self.app.session_interface.save_session(
                self.app, self.session, self.request
            )
`,
      'src/app.py': `"""Main application module."""
from src.sessions import SecureCookieSessionInterface
from src.ctx import RequestContext

class App:
    """Web application."""

    def __init__(self):
        self.session_interface = SecureCookieSessionInterface()

    def handle_request(self, request: dict) -> dict:
        ctx = RequestContext(self, request)
        ctx.push()
        # Process request...
        response = {"status": 200}
        ctx.pop()
        return response
`,
      'tests/test_sessions.py': `"""Tests for session handling."""
import pytest
from src.app import App

def test_basic_session():
    app = App()
    req = {"cookie": '{"user": "test"}'}
    resp = app.handle_request(req)
    assert resp["status"] == 200

def test_empty_cookie():
    app = App()
    req = {"cookie": ""}
    resp = app.handle_request(req)
    assert resp["status"] == 200

def test_null_session_handling():
    """This test fails because RequestContext.push() does not
    handle the case where open_session returns None."""
    app = App()
    app.session_interface.secret_key = ""  # Forces serializer to be None
    req = {"cookie": "some_data"}
    # This should not crash, but currently causes AttributeError
    # when save_session tries to serialize a None session
    resp = app.handle_request(req)
    assert resp["status"] == 200
`,
    },
    prompt:
      'There is a bug in this Python web framework. When the session secret key is empty, ' +
      'the application crashes because the request context does not handle null sessions ' +
      'properly. The test test_null_session_handling fails. Fix the bug so all tests pass. ' +
      'The fix likely requires changes in multiple files — trace the session lifecycle ' +
      'across the codebase to find all locations that need updating.',
    assert: async (rig) => {
      const toolCalls = rig.readToolLogs();

      // Verify the agent read the relevant files to understand the codebase
      const readCalls = toolCalls.filter(
        (call) => call.toolRequest.name === 'read_file',
      );
      const filesRead = readCalls.map((call) => {
        let args = call.toolRequest.args;
        if (typeof args === 'string') {
          try { args = JSON.parse(args); } catch { return ''; }
        }
        return (args as any)['path'] || (args as any)['file_path'] || '';
      });

      // Agent should have read at least ctx.py and sessions.py
      const readCtx = filesRead.some((f: string) => f.includes('ctx.py'));
      const readSessions = filesRead.some((f: string) => f.includes('sessions.py'));
      expect(
        readCtx && readSessions,
        'Agent should read both ctx.py and sessions.py to understand the session lifecycle',
      ).toBe(true);

      // Verify the agent edited ctx.py (the file with the actual bug)
      const editCalls = toolCalls.filter(
        (call) => call.toolRequest.name === 'replace',
      );
      const filesEdited = editCalls.map((call) => {
        let args = call.toolRequest.args;
        if (typeof args === 'string') {
          try { args = JSON.parse(args); } catch { return ''; }
        }
        return (args as any)['path'] || (args as any)['file_path'] || '';
      });
      const editedCtx = filesEdited.some((f: string) => f.includes('ctx.py'));
      expect(
        editedCtx,
        'Agent should edit ctx.py to handle null session from open_session',
      ).toBe(true);

      // Verify the fix: ctx.py should now handle None sessions
      const ctxContent = rig.readFile('src/ctx.py');
      const handlesNull =
        ctxContent.includes('make_null_session') ||
        ctxContent.includes('is None') ||
        ctxContent.includes('if self.session is None') ||
        ctxContent.includes('if not self.session');
      expect(
        handlesNull,
        'ctx.py should contain null session handling after the fix',
      ).toBe(true);
    },
  });

  /**
   * Sample task: Agent must navigate a multi-file TypeScript project
   * and understand cross-module dependencies to fix a type error.
   * Tests that the agent traces imports across files.
   */
  evalTest('USUALLY_PASSES', {
    name: 'should trace cross-module TypeScript dependencies to fix type error',
    files: {
      'src/types.ts': `export interface User {
  id: string;
  name: string;
  email: string;
}

export interface AuthToken {
  userId: string;
  expiresAt: number;
  // Missing: 'scope' field that auth.ts expects
}
`,
      'src/auth.ts': `import { AuthToken } from './types.js';

export function validateToken(token: AuthToken): boolean {
  if (Date.now() > token.expiresAt) {
    return false;
  }
  // BUG: 'scope' does not exist on AuthToken
  if (!token.scope || token.scope.length === 0) {
    return false;
  }
  return true;
}

export function createToken(userId: string, scope: string[]): AuthToken {
  return {
    userId,
    expiresAt: Date.now() + 3600000,
    scope, // Type error: 'scope' does not exist on AuthToken
  };
}
`,
      'src/middleware.ts': `import { validateToken } from './auth.js';
import { AuthToken } from './types.js';

export function authMiddleware(req: { headers: Record<string, string> }): boolean {
  const tokenStr = req.headers['authorization'];
  if (!tokenStr) return false;

  const token: AuthToken = JSON.parse(tokenStr);
  return validateToken(token);
}
`,
      'tsconfig.json': JSON.stringify(
        {
          compilerOptions: {
            target: 'ES2022',
            module: 'Node16',
            moduleResolution: 'Node16',
            strict: true,
            outDir: 'dist',
          },
          include: ['src/**/*.ts'],
        },
        null,
        2,
      ),
    },
    prompt:
      'This TypeScript project has type errors. The AuthToken interface in types.ts is missing ' +
      'a field that auth.ts expects. Fix the type error by updating the interface definition. ' +
      'Make sure to check all files that use AuthToken to ensure consistency.',
    assert: async (rig) => {
      // Verify the agent updated the types.ts file
      const typesContent = rig.readFile('src/types.ts');
      expect(
        typesContent.includes('scope'),
        'types.ts should include a scope field in AuthToken',
      ).toBe(true);

      // Verify the agent checked auth.ts for context
      const toolCalls = rig.readToolLogs();
      const readCalls = toolCalls.filter(
        (call) => call.toolRequest.name === 'read_file',
      );
      const readAuth = readCalls.some((call) => {
        let args = call.toolRequest.args;
        if (typeof args === 'string') {
          try { args = JSON.parse(args); } catch { return false; }
        }
        return ((args as any)['path'] || '').includes('auth.ts');
      });
      expect(
        readAuth,
        'Agent should read auth.ts to understand how AuthToken.scope is used',
      ).toBe(true);
    },
  });
});
