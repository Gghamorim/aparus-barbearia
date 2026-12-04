# Papitp Barber

Painel responsivo para gerenciamento da barbearia, com Python 3.10+, FastAPI, SQLite e frontend em HTML, CSS e JavaScript. A execução local dispensa credenciais de serviços externos.

| Arquivo | Responsabilidade |
| --- | --- |
| `app/main.py` | Cria a aplicação FastAPI e registra as rotas. |
| `app/api.py` | Expõe `GET /health`. |
| `app/config.py` | Carrega configurações do ambiente e protege a representação das credenciais com `SecretStr`. |
| `app/agent.py` | Define o contrato para processar uma mensagem e produzir uma resposta. |
| `app/booking.py` | Define os contratos de catálogo, disponibilidade, reserva, cancelamento e remarcação. |
| `app/booking_service.py` | Implementa o contrato de agenda no banco usado pelo painel. |
| `app/auth.py` e `app/panel_api.py` | Implementam autenticação, permissões e operações do painel. |
| `app/db.py` e `migrations/` | Inicializam o banco local. |
| `app/web/` | Contém as telas de login e do painel. |
| `.env.example` | Lista as variáveis de configuração com credenciais vazias. |

## Como executar no Windows

No PowerShell, a partir da pasta que contém este projeto, execute:

```powershell
cd barbearia-chatbot
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m app.create_admin gestor "Nome do administrador"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Use Python 3.10 ou superior. Se a sua instalação disponibilizar apenas o comando `python`, substitua `py` por `python` ao criar o ambiente virtual. A cópia do `.env` é opcional para o teste local. Informe uma senha de pelo menos 6 caracteres no comando de criação do administrador.

- Abra [o painel](http://127.0.0.1:8000/painel) e entre com a conta criada.
- Acesse [a documentação da API](http://127.0.0.1:8000/docs).
- Acesse [a rota de saúde](http://127.0.0.1:8000/health) e confirme a resposta `{"status":"ok"}`.

## Como usar o painel

### Acesso dos barbeiros e contato da barbearia

- Para conferir os cadastros existentes, entre como administrador e abra **Barbeiros**. Ao editar um barbeiro com acesso pendente, confira o login individual e preencha **Senha inicial** para habilitar a entrada. A conta mantém o mesmo identificador e os vínculos com a agenda.
- Para cadastrar outro profissional, use **Barbeiros → Cadastrar barbeiro**, informe um login exclusivo e defina a senha inicial. Cada barbeiro entra pela mesma tela de login com suas próprias credenciais.
- Use **Contato** para consultar ou alterar o telefone público da barbearia. `PANEL_CONTACT_PHONE` em `.env` fornece o valor inicial em formato internacional, com `+` seguido do código do país e do número. Uma alteração pelo painel fica no SQLite e passa a prevalecer sobre o valor inicial.
- Use **Serviços → Cadastrar serviço** para informar o nome, o preço e a duração de cada atendimento.

1. Cadastre um barbeiro com login e senha inicial, um serviço com preço e duração e o expediente da barbearia.
2. Abra a agenda e selecione **Novo agendamento**. A reserva verifica o expediente e a disponibilidade do barbeiro no momento da gravação.
3. Entre com a conta do barbeiro para consultar os próprios atendimentos e registrar conclusão, cancelamento ou falta.
4. Use **Relatórios** para consultar os totais e a receita dos atendimentos concluídos, pelo preço registrado na reserva.

O expediente padrão é de segunda a sábado, das 09:00 às 19:00, no fuso `America/Sao_Paulo`. Em **Expediente**, o administrador pode fechar dias ou reduzir o horário dentro desses limites. O horário de término do serviço deve caber no expediente. Quando um horário é recusado, o painel oferece até cinco alternativas para o mesmo profissional e serviço, buscando na data solicitada e nos dias seguintes dentro de uma janela de 14 dias.

`PANEL_DB_PATH` define o arquivo SQLite, que por padrão fica em `data/papitp.sqlite3`. Para publicar o painel, sirva-o por HTTPS e configure `PANEL_SECURE_COOKIE=true`. As senhas são armazenadas com hash scrypt e as sessões expiram após oito horas.

Execute os testes com `.\.venv\Scripts\python.exe -m unittest discover -s tests -v`.

## Fluxo previsto

1. O adaptador do WhatsApp entregará a mensagem recebida ao agente.
2. O agente conduzirá o atendimento com OpenAI e consultará o catálogo para oferecer serviços e barbeiros.
3. Após a escolha da data, a agenda oferecerá horários disponíveis no fuso da barbearia. Os horários enviados ao contrato de agenda deverão incluir o fuso.
4. O serviço de agenda disponível no painel já verifica a disponibilidade na gravação e na remarcação. A integração com o chatbot pode usar esse mesmo serviço. A persistência no Supabase permanece uma etapa futura.
5. Para cancelar ou remarcar, a agenda verificará se o agendamento pertence ao cliente identificado pelo canal.

Mantenha as credenciais futuras no ambiente de execução ou no arquivo local `.env`, que está no `.gitignore`.
