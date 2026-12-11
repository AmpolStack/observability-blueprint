
### RAM 

```bash
administrador@Ubuntu24:~$  free -h
               total        used        free      shared  buff/cache   available
Mem:           7,8Gi       5,0Gi       202Mi       359Mi       3,2Gi       2,8Gi
Swap:             0B          0B          0B
```

### vRAM

```bash
administrador@Ubuntu24:~$ lspci -v -s $(lspci | grep -iE 'vga|3d|display' | cut -d' ' -f1
> 
> )
00:0f.0 VGA compatible controller: VMware SVGA II Adapter (prog-if 00 [VGA controller])
        Subsystem: VMware SVGA II Adapter
        Flags: bus master, medium devsel, latency 64, IRQ 16
        I/O ports at 0840 [size=16]
        Memory at f0000000 (32-bit, prefetchable) [size=128M]
        Memory at ff000000 (32-bit, non-prefetchable) [size=8M]
        Expansion ROM at 000c0000 [disabled] [size=128K]
        Capabilities: <access denied>
        Kernel driver in use: vmwgfx
        Kernel modules: vmwgfx
```

## Almacenamiento en GB

```bash
administrador@Ubuntu24:~$ lsblk -o NAME,SIZE,MODEL,MOUNTPOINT
NAME                       SIZE MODEL                          MOUNTPOIN
sda                         50G Virtual disk                   
├─sda1                       1G                                /boot/efi
├─sda2                       2G                                /boot
└─sda3                    46,9G                                
  └─ubuntu--vg-ubuntu--lv 46,9G                                /
sr0                       1024M VMware Virtual SATA CDRW Drive 
```

```bash
administrador@Ubuntu24:~$ df -h
Filesystem                                                            Size  Used Avail Use% Mounted on
tmpfs                                                                 795M   15M  780M   2% /run
efivarfs                                                              256K   63K  189K  25% /sys/firmware/efi/efivars
/dev/mapper/ubuntu--vg-ubuntu--lv                                      47G   42G  2,2G  96% /
tmpfs                                                                 3,9G     0  3,9G   0% /dev/shm
tmpfs                                                                 5,0M     0  5,0M   0% /run/lock
/dev/sda2                                                             2,0G  202M  1,6G  12% /boot
/dev/sda1                                                             1,1G  6,2M  1,1G   1% /boot/efi
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/test/N8N            3,2T  2,3T  859G  74% /mnt/IE_backups/n8n
tmpfs                                                                 795M   12K  795M   1% /run/user/1000
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/produccion/N8N      3,2T  2,3T  859G  74% /mnt/IE_backups_verify_production/n8n
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/test/reportes       3,2T  2,3T  859G  74% /mnt/IE_backups_reports
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/produccion/Mongo    3,2T  2,3T  859G  74% /mnt/IE_backups_verify_production/mongo
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/produccion/Postgre  3,2T  2,3T  859G  74% /mnt/IE_backups_verify_production/postgres
administrador@Ubuntu24:~$ df -h -x tmpfs -x devtmpfs
Filesystem                                                            Size  Used Avail Use% Mounted on
efivarfs                                                              256K   63K  189K  25% /sys/firmware/efi/efivars
/dev/mapper/ubuntu--vg-ubuntu--lv                                      47G   42G  2,2G  96% /
/dev/sda2                                                             2,0G  202M  1,6G  12% /boot
/dev/sda1                                                             1,1G  6,2M  1,1G   1% /boot/efi
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/test/N8N            3,2T  2,3T  859G  74% /mnt/IE_backups/n8n
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/produccion/N8N      3,2T  2,3T  859G  74% /mnt/IE_backups_verify_production/n8n
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/test/reportes       3,2T  2,3T  859G  74% /mnt/IE_backups_reports
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/produccion/Mongo    3,2T  2,3T  859G  74% /mnt/IE_backups_verify_production/mongo
//192.168.100.209/Backup_iegrupo/Aplicativos/BKBD/produccion/Postgre  3,2T  2,3T  859G  74% /mnt/IE_backups_verify_production/postgres
```

