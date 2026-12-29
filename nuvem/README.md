# Imprimir pelo celular, com o PC desligado

Uma sessão do Claude na nuvem fatia e põe o pedido na fila; o Raspberry busca, manda a foto da mesa e só imprime
depois da confirmação da pessoa.

```
nuvem (fatiar.py) -> fila.py enviar -> API /jobs + S3 privado -> print_queue.py no Raspberry
   -> luz acesa, foto da mesa -> pessoa confirma -> tomada ligada (HA) -> OctoPrint imprime
   -> sincronizar_pasta.py baixa modelo e gcode para Documents\3D quando o PC liga
```

## Passo a passo (para o Claude)

1. `bash nuvem/setup.sh` (uma vez por sessão).
2. `python3 nuvem/fatiar.py peca.stl --material PLA -o Nome_PLA.gcode`. O nome do gcode leva o material (o site lê dali).
   Não há perfil para outros materiais: não invente temperatura.
3. `python3 nuvem/fila.py enviar Nome_PLA.gcode peca.stl --titulo "..." --material PLA --pasta GADGETS/Nome`.
4. Em até ~1 min: `fila.py foto <id> mesa.jpg`. **Mostre a foto**, com material, cor do filamento a colocar, tempo e
   gramas, e pergunte se pode imprimir.
5. Só com o sim da pessoa para **essa** foto: `fila.py confirmar <id> <bedKey>`. O pedido original não vale como sim.
   Se a mesa não estiver vazia ou a foto estiver escura, diga isso e use `fila.py nova-foto <id>` depois.
   A foto vale 30 min; a confirmação, 10 min.
6. `fila.py ver <id>`: `started` = começou; `failed` traz o motivo em `error`.

Modelos já impressos estão no site: `GET https://api.3d.vsoller.com.br/prints` traz `stlKey`, servido em
`https://3d.vsoller.com.br/<stlKey>`.

Chave: na nuvem, segredo de rede do host `api.3d.vsoller.com.br`, cabeçalho `x-api-key`. Nunca no repositório (é público).

Testes: `python backend/tests/test_jobs.py` e `python scripts/test_fila.py` (não tocam na AWS nem na impressora).
