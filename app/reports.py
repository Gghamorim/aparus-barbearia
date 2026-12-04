
def summarize(conn, starts, until, barber_id=None):
    filters = " WHERE p.starts>=? AND p.starts<?"
    params = [starts, until]
    if barber_id is not None:
        filters += " AND p.barber_id=?"
        params.append(barber_id)
    totals = conn.execute(
        """SELECT COUNT(*) AS total,
                  COUNT(CASE WHEN p.status='AGENDADO' THEN 1 END) AS scheduled,
                  COUNT(CASE WHEN p.status='CONCLUIDO' THEN 1 END) AS completed,
                  COUNT(CASE WHEN p.status='CANCELADO' THEN 1 END) AS cancelled,
                  COUNT(CASE WHEN p.status='FALTOU' THEN 1 END) AS absent,
                  COALESCE(SUM(CASE WHEN p.status='CONCLUIDO' THEN p.price_cents END), 0) AS revenue_cents
           FROM appointments p""" + filters,
        params,
    ).fetchone()
    breakdown = conn.execute(
        """SELECT a.name, COUNT(*) AS total,
                  COUNT(CASE WHEN p.status='CONCLUIDO' THEN 1 END) AS completed,
                  COALESCE(SUM(CASE WHEN p.status='CONCLUIDO' THEN p.price_cents END), 0) AS revenue_cents
           FROM appointments p JOIN accounts a ON a.id=p.barber_id""" + filters
        + " GROUP BY a.id,a.name ORDER BY a.name",
        params,
    )
    return {"totals": dict(totals), "barbers": [dict(row) for row in breakdown]}
