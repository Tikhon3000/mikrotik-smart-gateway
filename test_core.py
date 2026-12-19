import unittest
from unittest.mock import patch
import core as g

class Tests(unittest.TestCase):
    def test_graph(self):
        self.assertEqual(g.rate((2,0),(4,250000)),1000)
        self.assertEqual(g.rate((2,10),(4,1)),0)
        self.assertEqual(g.rate(None,(4,1)),0)

    def test_input(self):
        for v in ['127.0.0.1','bad','10.0.0.2;bad','8.8.8.8']:
            with self.assertRaises(ValueError):g.address(v)
        with self.assertRaises(ValueError):g.mac('example";')

    def test_classification(self):
        for service,domains in g.SERVICES.items():
            for d in domains.split():self.assertEqual(g.owner('cdn.'+d),service)
        for block in g.BLOCKS:self.assertEqual(g.owner(block),'Telegram')
        with self.assertRaises(ValueError):g.owner('notyoutube.com')

    def test_switches(self):
        a='10.1.2.3'
        m=':'.join(['02']*6)
        for mask in range(8):
            enabled=[k for i,k in enumerate(g.SERVICES) if mask & 1<<i]
            rules=[[g.PREFIX+k,'250',a,m,str(k not in enabled).lower()] for k in g.SERVICES]
            with patch.object(g,'rules',return_value=rules):
                state=g.read(lambda cmd:'1')
                self.assertEqual(state['services'],enabled)
                self.assertEqual(state['active'],bool(mask))
                self.assertEqual(state['total'],750)
                self.assertFalse(g.read(lambda cmd:'0')['active'])
    def test_rollback(self):
        seen=[]
        def execute(cmd):
            seen.append(cmd)
            if cmd=='second':raise ValueError('failure')
            return ''
        with patch.object(g,'plan',return_value=[('first','undo'),('second','never')]):
            with self.assertRaises(ValueError):g.apply(execute,(),[])
        self.assertEqual(seen,['first','second','undo'])

    def test_switch_plan(self):
        m=':'.join(['02']*6)
        class Router:
            host='10.1.2.1'
            pc='10.1.2.2'
            def __call__(self,cmd):
                if 'allow-remote' in cmd:return 'true'
                if 'gateway]' in cmd:return self.pc
                if 'fasttrack' in cmd:return '0'
                return '1'
        rr=[[g.PREFIX+k,'100','10.1.2.3',m,'false'] for k in g.SERVICES]
        with patch.object(g,'validate',return_value=('10.1.2.4',m)),patch.object(g,'rules',return_value=rr),patch.object(g,'rows',return_value=[('10.1.2.1/24','LAN')]):
            changes=g.plan(Router(),(),['Telegram'])
            self.assertEqual(len(changes),3)
            for cmd,undo in changes:
                self.assertIn('10.1.2.4',cmd)
                self.assertIn('10.1.2.3',undo)
                self.assertIn('disabled=no' if 'Telegram' in cmd else 'disabled=yes',cmd)

if __name__=='__main__':unittest.main()

