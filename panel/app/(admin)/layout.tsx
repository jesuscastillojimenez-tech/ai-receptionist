import { Marco } from '../../components/Marco'
import { ProveedorAlarma } from '../../lib/alarma'
import { Protegido } from '../../lib/sesion'

export default function LayoutAdmin({ children }: { children: React.ReactNode }) {
  return (
    <Protegido>
      <ProveedorAlarma>
        <Marco>{children}</Marco>
      </ProveedorAlarma>
    </Protegido>
  )
}
