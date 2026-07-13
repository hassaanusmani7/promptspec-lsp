import * as fs from 'fs';
import * as path from 'path';
import * as vscode from 'vscode';
import {
  LanguageClient,
  LanguageClientOptions,
  ServerOptions
} from 'vscode-languageclient/node';

// The client connects VS Code to the Python language server.
let client: LanguageClient | undefined;

/**
 * Use the Python interpreter from .venv when it exists.
 * This keeps the server dependencies local to the project.
 */
function findPython(context: vscode.ExtensionContext): string {
  const venvPython = process.platform === 'win32'
    ? context.asAbsolutePath(path.join('.venv', 'Scripts', 'python.exe'))
    : context.asAbsolutePath(path.join('.venv', 'bin', 'python'));

  if (fs.existsSync(venvPython)) {
    return venvPython;
  }

  // Fallback for a machine where no virtual environment was created yet.
  return process.platform === 'win32' ? 'python' : 'python3';
}

export function activate(context: vscode.ExtensionContext): void {
  const serverPath = context.asAbsolutePath(path.join('server', 'server.py'));

  // VS Code starts the Python server and communicates with it through stdio.
  const serverOptions: ServerOptions = {
    command: findPython(context),
    args: [serverPath]
  };

  // The client only sends .promptx documents to this language server.
  const clientOptions: LanguageClientOptions = {
    documentSelector: [{ scheme: 'file', language: 'promptspec' }],
    synchronize: {
      fileEvents: vscode.workspace.createFileSystemWatcher('**/*.promptx')
    }
  };

  client = new LanguageClient(
    'promptspec-lsp',
    'PromptSpec Language Server',
    serverOptions,
    clientOptions
  );

  client.start();
  context.subscriptions.push(client);

  // This command asks the server to translate the current PromptSpec file
  // into its final structured prompt text.
  const generateCommand = vscode.commands.registerCommand(
    'promptspec.generatePrompt',
    async () => {
      const editor = vscode.window.activeTextEditor;
      if (!editor || editor.document.languageId !== 'promptspec') {
        vscode.window.showWarningMessage('Open a .promptx file first.');
        return;
      }

      if (!client) {
        vscode.window.showErrorMessage('PromptSpec language server is not running.');
        return;
      }

      try {
        const result = await client.sendRequest<{
          output: string;
          diagnostics: string[];
        }>('promptspec/generate', {
          uri: editor.document.uri.toString(),
          text: editor.document.getText()
        });

        const preview = await vscode.workspace.openTextDocument({
          language: 'markdown',
          content: result.output
        });
        await vscode.window.showTextDocument(
          preview,
          vscode.ViewColumn.Beside,
          true
        );

        if (result.diagnostics.length > 0) {
          vscode.window.showInformationMessage(
            `Prompt preview created with ${result.diagnostics.length} diagnostic message(s).`
          );
        }
      } catch (error) {
        const message = error instanceof Error ? error.message : String(error);
        vscode.window.showErrorMessage(`Could not generate the prompt preview: ${message}`);
      }
    }
  );

  context.subscriptions.push(generateCommand);
}

export function deactivate(): Thenable<void> | undefined {
  return client?.stop();
}
